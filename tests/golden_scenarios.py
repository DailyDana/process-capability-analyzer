"""Deterministic analysis scenarios behind the English golden corpus.

``tests/fixtures/golden/`` freezes today's English output (interpretation texts,
warnings and the text of three PDF reports). Every scenario here is built from a
fixed-seed generator or from an example file, so the same call always gives the
same request and therefore the same text.

* ``SCENARIOS``: scenario name -> factory returning an :class:`AnalysisRequest`.
* ``scenario(name)``: the request together with the cleaning result of its raw
  column (``CASES`` holds the factories). The report needs the cleaning for its
  row counts and exclusion notes; pass it as ``cleaning=`` to the PDF helpers.
* ``run_scenario(name)``: run the analysis for one scenario.
* ``story_text(outcome, request, cleaning=..., lang="en")``: the content of the PDF report the
  capability page would build, as plain-text lines taken from the flowable list
  (independent of font and page layout). This is what the golden file freezes.
* ``pdf_text(outcome, request, cleaning=..., lang="en")``: the same report as text extracted
  from the PDF with pypdf; for "does it contain X" checks, not a golden.

Values are rounded to 4 decimals so that the request does not depend on
floating-point noise in the generator.
"""

# Data come from RandomState (frozen stream, NEP 19) and basic calls only; Generator streams may change between numpy versions.
from __future__ import annotations

import io
import re
from pathlib import Path
from unittest import mock
from typing import Callable, Optional, Sequence

import numpy as np
from pypdf import PdfReader
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
)

from app.data.validation import DetailedCleaning
from app.explain.derivations import capability_derivations
from app.i18n import t as _t
from app.interpret.thresholds import InterpretationThresholds
from app.reporting import pdf_report
from app.reporting.bundle import ExportMeta
from app.services.analysis import (
    AnalysisOutcome,
    AnalysisRequest,
    ChartKind,
    make_spec,
    run_analysis,
)
from app.services.data_loader import clean_column, load_table
from app.services.reporting import bundle_from_outcome

__all__ = [
    "SCENARIOS",
    "PDF_SCENARIOS",
    "FIXED_TIMESTAMP",
    "CHARACTERISTIC",
    "GENERATED_LABEL",
    "GENERATED_MASK",
    "CASES",
    "scenario",
    "run_scenario",
    "story_text",
    "pdf_bytes",
    "pdf_text",
]

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

#: ``ExportMeta.timestamp`` for every PDF in the corpus.
FIXED_TIMESTAMP = "2026-01-15 08:30"

#: The cover row whose value is the wall-clock time of the run, and its mask in ``story_text``.
GENERATED_LABEL = "Report generated"
GENERATED_MASK = "<timestamp>"

#: ``ExportMeta.characteristic`` for every PDF in the corpus.
CHARACTERISTIC = "Inside diameter"

#: Scenarios whose PDF story is frozen (``pdf_story_en.json``).
PDF_SCENARIOS = ("pistonrings", "process_unstable", "one_sided_spec", "excluded_rows")


# ---------------------------------------------------------------------------
# Building requests
# ---------------------------------------------------------------------------
def _case(
    values: Sequence[float],
    *,
    chart: ChartKind = ChartKind.XBAR_R,
    n: int = 5,
    usl: float | None = None,
    lsl: float | None = None,
    nominal: float | None = None,
    unit: str = "mm",
    **extra,
) -> tuple[AnalysisRequest, DetailedCleaning]:
    """Clean the raw column the way the page does, then describe the analysis.

    Returns the request and the cleaning result behind it (the report needs the
    row counts and exclusion reasons, which the request does not carry).
    Numbers are rounded to 4 decimals; anything else (blank, text, ``inf``) is
    passed to the cleaning layer untouched, so rows can be excluded.
    """
    cleaning = clean_column(
        [round(float(v), 4) if isinstance(v, (int, float, np.floating)) else v for v in values]
    )
    spec, errors, _ = make_spec(usl=usl, lsl=lsl, nominal=nominal, unit=unit)
    assert not errors, errors
    request = AnalysisRequest(
        values=tuple(cleaning.values),
        chart_kind=chart,
        subgroup_size=n,
        spec=spec,
        unit=unit,
        original_indices=tuple(cleaning.used_indices),
        **extra,
    )
    return request, cleaning


def _normal(seed: int, mean: float, sd: float, n: int) -> list[float]:
    return list(np.random.RandomState(seed).normal(mean, sd, n))


def _example_values(filename: str) -> list[float]:
    loaded = load_table((EXAMPLES / filename).read_bytes(), filename)
    assert loaded.ok, loaded.error
    return list(loaded.frame["measurement"].tolist())


def _skewed(seed: int, n: int) -> list[float]:
    """Right-skewed readings: 10 + 3 u^3 for uniform u (plain arithmetic on uniform draws)."""
    return list(10.0 + 3.0 * np.random.RandomState(seed).uniform(0.0, 1.0, n) ** 3)


def _drifting_subgroups() -> list[float]:
    """30 subgroups of 5: tight within a subgroup, mean creeping upward."""
    rng = np.random.RandomState(7)
    out: list[float] = []
    for k in range(30):
        out.extend(rng.normal(9.2 + 0.06 * k, 0.1, 5))
    return out


def _raw_with_bad_rows() -> list:
    """64 raw cells: 60 readings plus a blank, a text cell, an infinity and a None."""
    raw: list = _normal(61, 10.0, 0.3, 64)
    raw[3] = ""
    raw[17] = "abc"
    raw[18] = "inf"
    raw[41] = None
    return raw


def _ar1(seed: int, phi: float, n: int, mean: float = 10.0, sd: float = 0.2) -> list[float]:
    """Autoregressive series: x[t] = phi * x[t-1] + noise (stationary start)."""
    rng = np.random.RandomState(seed)
    noise = rng.normal(0.0, sd, n)
    x = np.empty(n)
    x[0] = noise[0] / np.sqrt(1.0 - phi * phi)
    for t in range(1, n):
        x[t] = phi * x[t - 1] + noise[t]
    return list(mean + x)


def _unstable_values() -> list[float]:
    vals = _normal(42, 10.0, 0.4, 60)
    vals[30] = 14.0  # gross outlier
    return vals


CASES: dict[str, Callable[[], tuple[AnalysisRequest, DetailedCleaning]]] = {
    # stable, capable (process_stable, capable/excellent band, well_centered)
    "process_stable": lambda: _case(_normal(42, 10.0, 0.4, 60), usl=12.0, lsl=8.0, nominal=10.0),
    # one gross outlier: process_unstable, rule_violations_detail
    "process_unstable": lambda: _case(_unstable_values(), usl=12.0, lsl=8.0, nominal=10.0),
    # Cp fine, mean pushed toward the USL: off_center
    "off_center": lambda: _case(_normal(11, 10.55, 0.2, 100), usl=11.0, lsl=9.0, nominal=10.0),
    # Cp and Cpk both below 1: excessive_variation, spec_margin_tight
    "excessive_variation": lambda: _case(_normal(12, 10.0, 0.5, 100), usl=11.0, lsl=9.0, nominal=10.0),
    # between-subgroup drift: long_term_drift
    "long_term_drift": lambda: _case(_drifting_subgroups(), usl=12.0, lsl=8.0, nominal=10.0),
    # USL only: one_sided_spec
    "one_sided_spec": lambda: _case(_normal(21, 10.0, 0.3, 60), usl=11.5),
    # LSL only
    "one_sided_lsl": lambda: _case(_normal(22, 10.0, 0.3, 60), lsl=8.5),
    # flat series: zero_variation
    "zero_variation": lambda: _case([10.0] * 40, usl=12.0, lsl=8.0, nominal=10.0),
    # 15 readings on an I-MR chart: small_sample
    "small_sample": lambda: _case(
        _normal(31, 10.0, 0.3, 15), chart=ChartKind.IMR, usl=11.5, lsl=8.5, nominal=10.0
    ),
    # 60 readings in subgroups of 5 = 12 subgroups: few_subgroups
    "few_subgroups": lambda: _case(_normal(32, 10.0, 0.3, 60), usl=11.5, lsl=8.5, nominal=10.0),
    # skewed data: non_normal
    "non_normal": lambda: _case(
        _skewed(33, 100),
        usl=13.0, lsl=9.0, nominal=11.0,
    ),
    # time order not attested: within_capability_not_assessed
    "within_capability_not_assessed": lambda: _case(
        _normal(34, 10.0, 0.3, 60), usl=11.5, lsl=8.5, nominal=10.0, time_ordered=False
    ),
    # positive lag-1 autocorrelation on an individuals chart
    "autocorrelation_positive": lambda: _case(
        _ar1(41, 0.7, 100), chart=ChartKind.IMR, usl=11.5, lsl=8.5, nominal=10.0
    ),
    # negative lag-1 autocorrelation (alternating readings)
    "autocorrelation_negative": lambda: _case(
        _ar1(42, -0.7, 100), chart=ChartKind.IMR, usl=11.5, lsl=8.5, nominal=10.0
    ),
    # same autocorrelated series with no specification: the finding goes to the warnings
    "no_spec_autocorrelated": lambda: _case(_ar1(41, 0.7, 100), chart=ChartKind.IMR),
    # no specification at all
    "no_spec": lambda: _case(_normal(51, 10.0, 0.3, 60)),
    # tolerance narrower than the natural spread, with non-default thresholds
    "spec_margin_tight": lambda: _case(
        _normal(35, 10.0, 0.3, 60), usl=10.6, lsl=9.4, nominal=10.0,
        interp_thresholds=InterpretationThresholds(
            marginal_min=0.5, capable_min=1.0, excellent_min=1.5
        ),
    ),
    # X-bar/S chart with subgroups of 10
    "xbar_s": lambda: _case(
        _normal(36, 10.0, 0.3, 200), chart=ChartKind.XBAR_S, n=10,
        usl=11.5, lsl=8.5, nominal=10.0,
    ),
    # blank, text and non-finite cells in the raw column: rows excluded, original row numbers kept
    "excluded_rows": lambda: _case(_raw_with_bad_rows(), usl=11.5, lsl=8.5, nominal=10.0),
    # the page's piston-ring example: limits from the first 25 subgroups
    "pistonrings": lambda: _case(
        _example_values("pistonrings.csv"), usl=74.05, lsl=73.95, nominal=74.0,
        n_baseline=25,
    ),
    "pistonrings_phase1": lambda: _case(
        _example_values("pistonrings_phase1.csv"), usl=74.05, lsl=73.95, nominal=74.0,
    ),
    # the page's individuals example (outlier and shift)
    "sample_measurements": lambda: _case(
        _example_values("sample_measurements.csv"), chart=ChartKind.IMR,
        usl=11.5, lsl=8.5, unit="",
    ),
}


#: Scenario name -> factory returning the scenario's :class:`AnalysisRequest`.
SCENARIOS: dict[str, Callable[[], AnalysisRequest]] = {
    name: (lambda make=make: make()[0]) for name, make in CASES.items()
}


def scenario(name: str) -> tuple[AnalysisRequest, DetailedCleaning]:
    """The request of one scenario and the cleaning result of its raw column."""
    return CASES[name]()


def run_scenario(name: str) -> AnalysisOutcome:
    """Run the analysis for one scenario (``ok`` is asserted by the tests)."""
    return run_analysis(SCENARIOS[name]())


# ---------------------------------------------------------------------------
# PDF report: bytes, story text (golden) and extracted text (smoke checks)
# ---------------------------------------------------------------------------
def _cleaning_for(request: AnalysisRequest, cleaning: Optional[DetailedCleaning]) -> DetailedCleaning:
    """The cleaning behind ``request``: the one given, or rebuilt when nothing was excluded.

    A request whose values are its rows one to one (no row excluded) has a
    cleaning that can be rebuilt from the values themselves. A request with
    excluded rows cannot (the request does not keep the raw cells or the
    reasons), so its cleaning must be passed, e.g. from :func:`scenario`.
    """
    if cleaning is not None:
        return cleaning
    n = len(request.values)
    if request.original_indices is None or tuple(request.original_indices) == tuple(range(n)):
        return clean_column(list(request.values))
    raise ValueError(
        "This request has excluded rows, so the report needs their cleaning result: "
        "pass cleaning=... (e.g. request, cleaning = scenario(name))."
    )


def _build_pdf(
    outcome: AnalysisOutcome,
    request: AnalysisRequest,
    cleaning: Optional[DetailedCleaning] = None,
    lang: str = "en",
) -> bytes:
    """The PDF the capability page would build for this analysis.

    The bundle comes from ``bundle_from_outcome``, the helper the capability
    page calls in section 8, with a fixed ``ExportMeta.timestamp``. The
    report's own "Report generated" line still carries the wall-clock time
    (masked in ``story_text``). ``lang`` is the report's language; the
    outcome must come from a request in the same language (``request.lang``).
    """
    assert request.lang == lang, (request.lang, lang)
    assert outcome.ok, outcome.error
    assert outcome.capability is not None and outcome.interpretation is not None, (
        "a PDF needs a specification (capability and interpretation)"
    )
    cleaning = _cleaning_for(request, cleaning)
    meta = ExportMeta(
        characteristic=CHARACTERISTIC,
        unit=request.unit or None,
        part_id="PART-001",
        machine="M-01",
        operator="Operator A",
        timestamp=FIXED_TIMESTAMP,
        source_file="golden.csv",
        notes="Golden corpus scenario",
    )
    bundle = bundle_from_outcome(
        outcome,
        meta=meta,
        values=request.values,
        cleaning=cleaning,
        chart_kind=request.chart_kind,
        rule_set=request.rule_set,
        lang=lang,
    )
    data = pdf_report.build_pdf_bytes(
        bundle,
        outcome.chart_models,
        derivations=capability_derivations(
            outcome.capability, outcome.within_estimator_used, outcome.within_detail
        ),
        lang=lang,
    )
    assert data[:5] == b"%PDF-"
    return data


def pdf_bytes(
    outcome: AnalysisOutcome,
    request: AnalysisRequest,
    *,
    cleaning: Optional[DetailedCleaning] = None,
    lang: str = "en",
) -> bytes:
    """The report as PDF bytes in ``lang`` (the request must be in the same language).

    ``cleaning`` is the cleaning result behind ``request``; it may be left out
    only when no row was excluded (see :func:`scenario`).
    """
    return _build_pdf(outcome, request, cleaning, lang)


def pdf_text(
    outcome: AnalysisOutcome,
    request: AnalysisRequest,
    *,
    cleaning: Optional[DetailedCleaning] = None,
    lang: str = "en",
) -> str:
    """Text extracted from the PDF with ``pypdf``, every whitespace run as one space.

    Not a golden: line breaks, page splits and repeated table headers depend on
    font and layout. Use it for "does the text contain X" checks only.
    """
    reader = PdfReader(io.BytesIO(pdf_bytes(outcome, request, cleaning=cleaning, lang=lang)))
    raw = " ".join(page.extract_text() for page in reader.pages)
    return re.sub(r"\s+", " ", raw).strip()


def _flowable_lines(flowable: object) -> list[str]:
    """One flowable as plain text lines (nothing for decoration)."""
    if isinstance(flowable, (list, tuple)):
        return [ln for item in flowable for ln in _flowable_lines(item)]
    if isinstance(flowable, Paragraph):
        return [flowable.getPlainText()]
    if isinstance(flowable, Table):
        lines = []
        for row in flowable._cellvalues:
            cells = []
            for cell in row:
                cells.append(
                    " ".join(_flowable_lines(cell)) if isinstance(cell, (Paragraph, list, tuple))
                    else ("" if cell is None else str(cell))
                )
            lines.append(" | ".join(cells))
        return lines
    if isinstance(flowable, Image):
        return ["<image>"]
    if isinstance(flowable, PageBreak):
        return ["<pagebreak>"]
    if isinstance(flowable, KeepTogether):
        return _flowable_lines(flowable._content)
    if isinstance(flowable, (Spacer, HRFlowable)):
        return []  # layout only
    raise TypeError(f"story_text does not know the flowable {type(flowable).__name__}")


def story_text(
    outcome: AnalysisOutcome,
    request: AnalysisRequest,
    *,
    cleaning: Optional[DetailedCleaning] = None,
    lang: str = "en",
) -> list[str]:
    """The report's content as a list of text lines, independent of font and layout.

    ``SimpleDocTemplate.build`` is patched to capture the flowable list that
    ``build_pdf_bytes`` assembles, which is then flattened in order: a
    Paragraph is its plain text, a Table is one line per row with the cells
    joined by `` | ``, an Image is ``<image>``, a PageBreak is ``<pagebreak>``;
    Spacers and rules are left out. The Report generated row (wall-clock time) is
    masked as ``Report generated | <timestamp>``. This is the golden form of the PDF.
    """
    captured: list[list] = []
    real_build = SimpleDocTemplate.build

    def capture(self, flowables, *args, **kwargs):
        captured.append(list(flowables))
        return real_build(self, flowables, *args, **kwargs)

    with mock.patch.object(SimpleDocTemplate, "build", capture):
        pdf_bytes(outcome, request, cleaning=cleaning, lang=lang)
    assert len(captured) == 1
    lines = _flowable_lines(captured[0])
    # The cover's "Report generated" row comes from datetime.now() inside the
    # builder, so it is masked unconditionally; no other line is touched.
    label = _t("pdf.cover.generated", lang)   # GENERATED_LABEL in English
    masked = [i for i, line in enumerate(lines) if line.startswith(label + " | ")]
    assert len(masked) == 1, f"expected one '{label}' row, found {len(masked)}"
    lines[masked[0]] = f"{label} | {GENERATED_MASK}"
    return lines
