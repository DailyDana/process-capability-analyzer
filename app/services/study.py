"""Capability study over several characteristics of one data table.

A study is a wide table (one column per characteristic, rows in production
order) plus one specification per characteristic. For each specification the
service cleans its column on its own, runs the validated single-characteristic
engine (:func:`app.services.analysis.run_analysis`) and builds the same report
bundle the capability page builds. Nothing is computed here beyond picking the
inputs, so every number in a study is the number the single analysis gives.

The characteristics are then classified (failed, indeterminate, unstable, not
capable, marginal, capable) and ranked worst first.

Aligned subgroups: for subgrouped, time-ordered data a subgroup is a block of
``n`` consecutive rows of the sheet (block ``k`` holds the rows whose original
position ``// n`` is ``k``). A block with any row dropped by the cleaning, and
an incomplete block at the end, is left out as a whole, so a blank cell in the
middle of a column does not shift the boundaries of the subgroups after it.
The left-out blocks are reported per characteristic.

Trailing blanks: in a wide table a shorter column is padded with blank cells
up to the length of the longest one. Rows after the last non-blank cell of a
column are not inputs of that characteristic: they are not counted, noted or
cut into blocks. Blanks in the middle of a column are handled as usual.

Like the other services, ordinary user errors never raise: a characteristic
that cannot be analysed comes back as ``FAILED`` with the reason in
``outcome.error``, and the others go on.
"""

from __future__ import annotations

import math
import numbers
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Sequence

import pandas as pd

from app.data.validation import DetailedCleaning, RowStatus
from app.i18n import DEFAULT_LANG, check_lang, t
from app.interpret.thresholds import InterpretationThresholds
from app.reporting.bundle import AnalysisBundle, ExportMeta
from app.services.analysis import (
    AnalysisOutcome,
    AnalysisRequest,
    ChartKind,
    make_spec,
    run_analysis,
)
from app.services.data_loader import clean_column
from app.services.reporting import bundle_from_outcome
from app.spc.rules import RuleSet
from app.statistics.variation import WithinEstimator

__all__ = [
    "CharacteristicSpec",
    "StudyOptions",
    "StudyStatus",
    "CharacteristicResult",
    "StudyOutcome",
    "auto_chart",
    "aligned_subgroups",
    "run_study",
]


@dataclass(frozen=True, slots=True)
class CharacteristicSpec:
    """One row of the specification table.

    ``error`` carries a problem the loader found in the row; such a
    characteristic is reported as failed with that text and not analysed.
    """

    name: str
    lsl: Optional[float] = None
    usl: Optional[float] = None
    nominal: Optional[float] = None
    unit: Optional[str] = None
    subgroup_size: Optional[int] = None      # None -> StudyOptions.subgroup_size
    chart: Optional[ChartKind] = None        # None -> auto_chart(subgroup_size)
    error: Optional[str] = None


@dataclass(frozen=True, slots=True)
class StudyOptions:
    """Settings shared by every characteristic of a study.

    ``lang`` is the language of every text of the study (reasons, warnings,
    interpretation) and is passed into each ``AnalysisRequest``. It is a
    configuration value chosen by the caller, not user data: it must be one of
    :data:`app.i18n.LANGS`, and :func:`run_study` raises ``ValueError`` for any
    other value. This is the one input on which ``run_study`` raises.
    """

    subgroup_size: int = 5
    rule_set: RuleSet = RuleSet.NELSON
    within_estimator: WithinEstimator = WithinEstimator.AUTO
    time_ordered: bool = True
    interp_thresholds: InterpretationThresholds = field(default_factory=InterpretationThresholds)
    #: Language of the study's texts (see app.i18n); passed into every AnalysisRequest.
    lang: str = DEFAULT_LANG


class StudyStatus(str, Enum):
    """Verdict for one characteristic, declared worst first."""

    FAILED = "failed"
    INDETERMINATE = "indeterminate"
    UNSTABLE = "unstable"
    NOT_CAPABLE = "not_capable"
    MARGINAL = "marginal"
    CAPABLE = "capable"


_STATUS_RANK = {status: rank for rank, status in enumerate(StudyStatus)}


@dataclass(frozen=True, slots=True)
class CharacteristicResult:
    """Everything the study produced for one characteristic."""

    spec: CharacteristicSpec
    status: StudyStatus
    chart_kind: ChartKind
    subgroup_size: int
    request: Optional[AnalysisRequest]       # None when the column was missing or the spec invalid
    outcome: AnalysisOutcome                 # ok=False carries the reason
    cleaning: Optional[DetailedCleaning]
    bundle: Optional[AnalysisBundle]         # None when outcome.ok is False
    governing_index: Optional[float]         # min of the available Cpk and Ppk (finite), else None
    #: (first, last) original row positions of subgroup blocks left out as incomplete.
    dropped_subgroups: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class StudyOutcome:
    """Result of a study: one result per specification, plus the ranking."""

    ok: bool                                  # False only when nothing could be analysed
    error: str = ""
    results: tuple[CharacteristicResult, ...] = ()      # in specification order
    ranked: tuple[int, ...] = ()                        # indices into results, worst first
    unspecified_columns: tuple[str, ...] = ()           # data columns with no specification row
    source_name: str = ""
    lang: str = "en"


def auto_chart(subgroup_size: int) -> ChartKind:
    """Chart family for a subgroup size: 1 -> I-MR, 2..8 -> X-bar/R, 9 and more -> X-bar/S."""
    n = int(subgroup_size)
    if n < 1:
        raise ValueError(f"The subgroup size must be at least 1; got {subgroup_size}.")
    if n == 1:
        return ChartKind.IMR
    if n <= 8:
        return ChartKind.XBAR_R
    return ChartKind.XBAR_S


def aligned_subgroups(
    cleaning: DetailedCleaning, subgroup_size: int
) -> tuple[tuple[int, ...], tuple[tuple[int, int], ...]]:
    """Rows kept under the aligned-subgroup rule, and the blocks left out.

    The column's rows (``cleaning.records``, original positions ``0..N-1``) are
    cut into blocks of ``subgroup_size``. A block is kept only when it is
    complete and every row in it survived the cleaning. Returns the kept
    original row positions, in order, and ``(first, last)`` for each left-out
    block. Raises ``ValueError`` when ``subgroup_size`` is not a whole number
    of at least 1.
    """
    if (
        isinstance(subgroup_size, bool)
        or not isinstance(subgroup_size, numbers.Integral)
        or subgroup_size < 1
    ):
        raise ValueError(
            f"The subgroup size must be a whole number of at least 1; got {subgroup_size!r}."
        )
    n = int(subgroup_size)
    used = set(cleaning.used_indices)
    n_rows = len(cleaning.records)
    kept: list[int] = []
    dropped: list[tuple[int, int]] = []
    for start in range(0, n_rows, n):
        block = range(start, min(start + n, n_rows))
        if len(block) == n and all(i in used for i in block):
            kept.extend(block)
        else:
            dropped.append((block[0], block[-1]))
    return tuple(kept), tuple(dropped)


def _cell(value: Any) -> Any:
    """pandas' missing markers as None (the cleaning layer reads ``pd.NA`` as text)."""
    if value is pd.NA or value is pd.NaT:
        return None
    return value


def _is_empty(value: Any) -> bool:
    """An empty cell: None, NaN or text of only blanks (pandas' NA is None by now)."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def _trim_trailing_blanks(raw: list) -> list:
    """The column without the empty cells after its last non-empty cell.

    Only empty cells (None, NaN, empty or blank text) are padding. A missing
    marker the operator typed (``-``, ``n/a``, ``NA`` ...) belongs to the
    column: the cleaning layer reads it as missing and notes it.
    """
    end = len(raw)
    while end and _is_empty(raw[end - 1]):
        end -= 1
    return raw[:end]


def _number_problem(label: str, value: Any, lang: str = DEFAULT_LANG) -> str:
    """Why a limit value is not usable as a number ("" when it is a real number or absent)."""
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return t("study.err.not_a_number", lang, label=label, value=repr(value))
    return ""


def _failed(
    spec: CharacteristicSpec,
    message: str,
    *,
    chart_kind: ChartKind,
    subgroup_size: int,
    request: Optional[AnalysisRequest] = None,
    cleaning: Optional[DetailedCleaning] = None,
    outcome: Optional[AnalysisOutcome] = None,
    dropped: tuple[tuple[int, int], ...] = (),
) -> CharacteristicResult:
    return CharacteristicResult(
        spec=spec,
        status=StudyStatus.FAILED,
        chart_kind=chart_kind,
        subgroup_size=subgroup_size,
        request=request,
        outcome=outcome if outcome is not None else AnalysisOutcome(ok=False, error=message),
        cleaning=cleaning,
        bundle=None,
        governing_index=None,
        dropped_subgroups=dropped,
    )


def _governing_index(outcome: AnalysisOutcome) -> Optional[float]:
    """Smallest of the available Cpk and Ppk; None when none is available or one is NaN.

    The result may be infinite (zero variation): ``+inf`` is indeterminate for
    the caller, ``-inf`` (no spread, mean outside the specification) is an
    ordinary, very low index.
    """
    cap = outcome.capability
    if cap is None:
        return None
    candidates = []
    if cap.capability is not None and cap.capability.cpk is not None:
        candidates.append(float(cap.capability.cpk))
    if cap.performance is not None and cap.performance.cpk is not None:
        candidates.append(float(cap.performance.cpk))
    if not candidates or any(math.isnan(c) for c in candidates):
        return None
    return min(candidates)


def _classify(
    outcome: AnalysisOutcome, thresholds: InterpretationThresholds
) -> tuple[StudyStatus, Optional[float]]:
    if not outcome.ok:
        return StudyStatus.FAILED, None
    index = _governing_index(outcome)
    if index is None or index == math.inf:
        return StudyStatus.INDETERMINATE, None
    if outcome.stability is not None and not outcome.stability.is_stable:
        return StudyStatus.UNSTABLE, index
    if index < thresholds.marginal_min:
        return StudyStatus.NOT_CAPABLE, index
    if index < thresholds.capable_min:
        return StudyStatus.MARGINAL, index
    return StudyStatus.CAPABLE, index


def _resolve_design(spec: CharacteristicSpec, options: StudyOptions) -> tuple[ChartKind, int, str]:
    """Chart kind and subgroup size for one characteristic, and an error message ("" if fine).

    An I-MR chart always works on individual readings (subgroup size 1), as on
    the capability page. When the design is invalid the returned kind and size
    are only placeholders for the failed result.
    """
    lang = options.lang
    raw = spec.subgroup_size if spec.subgroup_size is not None else options.subgroup_size
    try:
        size = int(raw)
        valid_size = size == raw and size >= 1 and not isinstance(raw, bool)
    except (TypeError, ValueError, OverflowError):  # OverflowError: int(inf)
        size, valid_size = 0, False
    kind: Optional[ChartKind] = None
    if spec.chart is not None:
        try:
            kind = ChartKind(spec.chart)
        except ValueError:
            return ChartKind.IMR, max(size, 0), t(
                "study.err.unknown_chart", lang, chart=repr(spec.chart)
            )
    if not valid_size:
        return kind or ChartKind.IMR, max(size, 0), t(
            "study.err.subgroup_size", lang, value=repr(raw)
        )
    if kind is None:
        kind = auto_chart(size)
    elif kind is ChartKind.IMR:
        if spec.subgroup_size is not None and size > 1:
            return kind, size, t("study.err.imr_subgroup", lang, size=size)
    elif size < 2:
        return kind, size, t(
            "study.err.xbar_subgroup", lang, chart=t(f"term.chart.{kind.value}", lang), size=size
        )
    if kind is ChartKind.IMR:
        size = 1
    return kind, size, ""


def _match_key(name: Any) -> str:
    """A name for matching a specification to a data column: NFC (a decomposed ``ç`` is
    ``ç``), stripped."""
    return unicodedata.normalize("NFC", str(name)).strip()


def _column_positions(frame: pd.DataFrame) -> dict[str, list[int]]:
    positions: dict[str, list[int]] = {}
    for pos, col in enumerate(frame.columns):
        positions.setdefault(_match_key(col), []).append(pos)
    return positions


def _sheet_rows(frame: pd.DataFrame) -> Optional[list[int]]:
    """Physical sheet row of each data row (study loader), or None if it is not known."""
    rows = frame.attrs.get("row_numbers")
    if isinstance(rows, list) and len(rows) == len(frame) and all(isinstance(r, int) for r in rows):
        return rows
    return None


def _analyse_one(
    frame: pd.DataFrame,
    spec: CharacteristicSpec,
    options: StudyOptions,
    positions: dict[str, list[int]],
    seen: set[str],
    source_name: str,
) -> CharacteristicResult:
    lang = options.lang
    name = str(spec.name).strip()
    key = _match_key(spec.name)
    kind, size, design_error = _resolve_design(spec, options)

    def fail(message: str, **extra) -> CharacteristicResult:
        return _failed(spec, message, chart_kind=kind, subgroup_size=size, **extra)

    duplicate = key in seen
    seen.add(key)
    if spec.error:
        return fail(spec.error)
    if duplicate:
        return fail(t("study.err.duplicate", lang, name=name))
    if design_error:
        return fail(design_error)
    if spec.lsl is None and spec.usl is None:
        return fail(t("study.err.no_limits", lang, name=name))
    problems = [
        _number_problem(t(f"term.limit.{limit}", lang), value, lang)
        for limit, value in (("lsl", spec.lsl), ("usl", spec.usl), ("nominal", spec.nominal))
    ]
    if any(problems):
        return fail(" ".join(p for p in problems if p))
    try:
        # Spec warnings are not carried: the capability page only shows them on screen.
        limits, errors, _ = make_spec(
            usl=spec.usl, lsl=spec.lsl, nominal=spec.nominal, unit=spec.unit
        )
    except (TypeError, ValueError, OverflowError) as exc:  # last guard: never raise for user input
        return fail(t("study.err.invalid_spec_detail", lang, name=name, detail=exc))
    if errors or limits is None:
        return fail(" ".join(errors) or t("study.err.invalid_spec", lang, name=name))
    columns = positions.get(key, [])
    if not columns:
        return fail(t("study.err.column_missing", lang, name=name))
    if len(columns) > 1:
        return fail(t("study.err.column_duplicate", lang, name=name))

    raw = _trim_trailing_blanks([_cell(v) for v in frame.iloc[:, columns[0]].tolist()])
    cleaning = clean_column(raw)
    dropped: tuple[tuple[int, int], ...] = ()
    if kind is not ChartKind.IMR and size > 1 and options.time_ordered:
        kept, dropped = aligned_subgroups(cleaning, size)
        n_valid = len(cleaning.used_indices)
        if n_valid and not kept:
            return fail(
                t("study.err.no_complete_subgroup", lang, name=name, n_valid=n_valid, size=size),
                cleaning=cleaning,
                dropped=dropped,
            )
        by_index = {r.original_index: r.value for r in cleaning.records if r.is_used}
        values = tuple(float(by_index[i]) for i in kept)
        indices = kept
    else:
        values = tuple(float(v) for v in cleaning.values)
        indices = tuple(cleaning.used_indices)

    request = AnalysisRequest(
        values=values,
        original_indices=indices,
        spec=limits,
        unit=spec.unit,
        chart_kind=kind,
        subgroup_size=size,
        rule_set=options.rule_set,
        within_estimator=options.within_estimator,
        time_ordered=options.time_ordered,
        interp_thresholds=options.interp_thresholds,
        lang=lang,
    )
    outcome = run_analysis(request)
    status, index = _classify(outcome, options.interp_thresholds)
    if status is StudyStatus.FAILED:
        return fail(outcome.error, request=request, cleaning=cleaning, outcome=outcome, dropped=dropped)
    bundle = bundle_from_outcome(
        outcome,
        meta=ExportMeta(characteristic=name, unit=spec.unit, source_file=source_name or None),
        values=values,
        cleaning=cleaning,
        chart_kind=kind,
        rule_set=options.rule_set,
        dropped_subgroups=dropped,
        lang=lang,
        row_numbers=_sheet_rows(frame),
    )
    return CharacteristicResult(
        spec=spec,
        status=status,
        chart_kind=kind,
        subgroup_size=size,
        request=request,
        outcome=outcome,
        cleaning=cleaning,
        bundle=bundle,
        governing_index=index,
        dropped_subgroups=dropped,
    )


def _rank(results: Sequence[CharacteristicResult]) -> tuple[int, ...]:
    """Worst status first; within a status the smallest governing index first (None first)."""

    def key(i: int) -> tuple:
        r = results[i]
        index = r.governing_index
        return (_STATUS_RANK[r.status], index is not None, index if index is not None else 0.0, i)

    return tuple(sorted(range(len(results)), key=key))


def run_study(
    frame: pd.DataFrame,
    specs: Sequence[CharacteristicSpec],
    options: StudyOptions = StudyOptions(),
    *,
    source_name: str = "",
) -> StudyOutcome:
    """Analyse every specified characteristic of ``frame``.

    Data columns match specification names after ``str(...).strip()`` and NFC
    normalisation on both sides. ``ok`` is ``False`` only when there is no specification or no
    characteristic could be analysed; the per-characteristic results are filled
    in either case. Never raises for user data; raises ``ValueError`` only for
    an unsupported ``options.lang`` (see :class:`StudyOptions`).
    """
    check_lang(options.lang)  # a programming error, refused before any work
    positions = _column_positions(frame)
    seen: set[str] = set()
    results = tuple(
        _analyse_one(frame, spec, options, positions, seen, source_name) for spec in specs
    )
    specified = {_match_key(s.name) for s in specs}
    unspecified = tuple(
        str(frame.columns[cols[0]]).strip() for key, cols in positions.items() if key not in specified
    )
    ranked = _rank(results)

    error = ""
    if not results:
        error = t("study.err.no_characteristics", options.lang)
    elif all(r.status is StudyStatus.FAILED for r in results):
        error = t("study.err.none_analysed", options.lang, n=len(results))
    return StudyOutcome(
        ok=not error,
        error=error,
        results=results,
        ranked=ranked,
        unspecified_columns=unspecified,
        source_name=source_name,
        lang=options.lang,
    )
