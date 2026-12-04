"""Report-bundle construction shared by the capability page and the study service.

The capability page used to assemble its :class:`AnalysisBundle` inline. The
study service needs exactly the same bundle for every characteristic, so the
assembly lives here, once: the page and ``run_study`` call
:func:`bundle_from_outcome` and therefore produce the same report content from
the same analysis.

Nothing is computed here; the bundle only echoes results of the validated
layers.
"""

from __future__ import annotations

from typing import Optional, Sequence

from app.data.validation import DetailedCleaning, RowRecord, RowStatus
from app.i18n import DEFAULT_LANG, check_lang, t
from app.reporting.bundle import AnalysisBundle, ExportMeta, MethodologyInfo
from app.services.analysis import AnalysisOutcome, ChartKind
from app.spc.rules import RuleSet

__all__ = ["chart_type_label", "bundle_from_outcome", "dropped_subgroup_note"]

#: The label the capability page shows for each chart family (first word of its option).
_CHART_TYPE_LABELS = {
    ChartKind.XBAR_R: "X̄–R",
    ChartKind.XBAR_S: "X̄–S",
    ChartKind.IMR: "I–MR",
}


def chart_type_label(kind: ChartKind) -> str:
    """The chart label used in the report's "Control chart" row."""
    return _CHART_TYPE_LABELS[ChartKind(kind)]


def dropped_subgroup_note(first: int, last: int, lang: str = DEFAULT_LANG) -> str:
    """Exclusion note for a subgroup block left out because it was incomplete."""
    return t("note.dropped_subgroup", lang, first=first, last=last)


#: Catalogue key of the reason for each excluded row status (app.data.validation).
_REASON_KEYS = {
    RowStatus.MISSING: "note.reason.missing",
    RowStatus.NON_NUMERIC: "note.reason.non_numeric",
    RowStatus.NON_FINITE: "note.reason.non_finite",
}


def _row_reason(record: RowRecord, lang: str) -> str:
    """Why a row was excluded, in ``lang``.

    English is the cleaning layer's own text. Another language rebuilds it
    from the row status (and, for a cell that is not a number, the cell's
    ``repr`` as the cleaning layer quotes it); a status without a known text
    keeps the cleaning layer's text.
    """
    key = _REASON_KEYS.get(record.status)
    if lang == DEFAULT_LANG or key is None:
        return record.reason
    if record.status is RowStatus.NON_NUMERIC:
        return t(key, lang, raw=repr(record.raw))
    return t(key, lang)


def bundle_from_outcome(
    outcome: AnalysisOutcome,
    *,
    meta: ExportMeta,
    values: Sequence[float],
    cleaning: DetailedCleaning,
    chart_kind: ChartKind,
    rule_set: RuleSet,
    dropped_subgroups: Sequence[tuple[int, int]] = (),
    lang: str = DEFAULT_LANG,
    row_numbers: Optional[Sequence[int]] = None,
) -> AnalysisBundle:
    """The export bundle for one successful analysis with a specification.

    ``values`` are the measurements that were handed to ``run_analysis`` and
    ``cleaning`` is the cleaning result of the raw column they came from.

    ``dropped_subgroups`` lists (first, last) original row positions of whole
    subgroup blocks that were left out before the analysis (study service,
    aligned subgroups). Their rows are removed from the measurement indices,
    counted as excluded and explained in the exclusion notes. With no dropped
    blocks the bundle is exactly the one the capability page has always built.

    ``lang`` is the language of the exclusion notes and of the control-limit
    description (the analysis texts are in ``outcome``'s own language).

    ``row_numbers`` maps each original row position to the row number the
    customer sees in the source file (study loader: the physical sheet row).
    The exclusion notes then cite those rows. Without it, or when it does not
    cover every position, the notes cite the 0-based positions, which is what
    the capability page shows in its own preview. Chart points and rule
    violations keep the positions either way: they number chart points, not
    rows of the file.

    Raises ``ValueError`` when the outcome has no capability or interpretation
    (no specification, or a failed analysis), or when ``values`` does not match
    the rows the cleaning and the dropped blocks leave.
    """
    check_lang(lang)
    if outcome.capability is None or outcome.interpretation is None:
        raise ValueError(
            "A report bundle needs a capability report and an interpretation; "
            "the analysis has none (no specification limits, or it failed)."
        )
    blocks = tuple((int(a), int(b)) for a, b in dropped_subgroups)

    def _in_dropped_block(index: int) -> bool:
        return any(a <= index <= b for a, b in blocks)

    indices = [i for i in cleaning.used_indices if not _in_dropped_block(i)]
    if len(indices) != len(values):
        raise ValueError(
            f"{len(values)} value(s) were given but the cleaning and the dropped subgroups "
            f"leave {len(indices)} row(s)."
        )
    n_dropped_in_blocks = len(cleaning.used_indices) - len(indices)
    covered = row_numbers is not None and len(row_numbers) >= len(cleaning.records)

    def _row(index: int) -> int:
        return int(row_numbers[index]) if covered else index  # type: ignore[index]

    notes = tuple(t("note.row", lang, row=_row(r.original_index), reason=_row_reason(r, lang))
                  for r in cleaning.excluded)
    notes += tuple(dropped_subgroup_note(_row(a), _row(b), lang) for a, b in blocks)
    return AnalysisBundle.from_evaluations(
        meta=meta,
        capability=outcome.capability,
        interpretation=outcome.interpretation,
        descriptive=outcome.descriptive,
        measurements=list(values),
        measurement_indices=indices,
        evaluations=[outcome.location_eval, outcome.dispersion_eval],
        methodology=MethodologyInfo(
            data_regime=outcome.data_regime.value if outcome.data_regime else None,
            chart_type=chart_type_label(chart_kind),
            subgroup_size=outcome.subgroup_size,
            n_subgroups=outcome.n_subgroups,
            within_estimator=outcome.within_estimator_used,
            rule_set=rule_set.value,
            n_input_rows=cleaning.report.n_input,
            n_used=outcome.n_used,
            n_excluded=cleaning.report.n_dropped + n_dropped_in_blocks,
            exclusion_notes=notes,
            control_limits=outcome.phase.describe(lang) if outcome.phase else None,
        ),
    )
