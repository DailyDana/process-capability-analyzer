"""English golden corpus: today's interpretation texts and PDF content, frozen.

The files in ``tests/fixtures/golden/`` were generated from the code as it was
before the Turkish report work. Later changes (language parameter, catalogue,
PDF builder, PDF font) must leave this English output exactly as it is, so each
scenario is re-run and compared with the stored text, character for character.

The PDF is frozen at story level (the flowables ``build_pdf_bytes`` hands to
ReportLab, flattened to text lines), not as text extracted from the PDF file:
line breaks, page splits and repeated table headers depend on font and layout.

Regenerating is a deliberate act and never happens in a normal run::

    GOLDEN_REGENERATE=1 pytest tests/test_golden_en.py

A failing comparison means the code changed the English text. Fix the code, not
the file.
"""

from __future__ import annotations

import io
import json
import os
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest
from pypdf import PdfReader

from app.reporting import pdf_report
from app.services.analysis import run_analysis
from tests.golden_scenarios import (
    CHARACTERISTIC,
    GENERATED_LABEL,
    GENERATED_MASK,
    PDF_SCENARIOS,
    SCENARIOS,
    pdf_bytes,
    pdf_text,
    run_scenario,
    scenario,
    story_text,
)

GOLDEN_DIR = Path(__file__).resolve().parent / "fixtures" / "golden"
INTERPRETATION_FILE = GOLDEN_DIR / "interpretation_en.json"
PDF_FILE = GOLDEN_DIR / "pdf_story_en.json"

REGENERATE = os.environ.get("GOLDEN_REGENERATE") == "1"
#: A continuous-integration run: ``CI`` set to anything but empty, 0, false or no.
IN_CI = os.environ.get("CI", "").strip().lower() not in ("", "0", "false", "no")
_skip_when_regenerating = pytest.mark.skipif(
    REGENERATE, reason="GOLDEN_REGENERATE=1: the golden files are being rewritten"
)
_CI_REGENERATE_MESSAGE = (
    "GOLDEN_REGENERATE=1 is set in a CI run: every golden comparison would be skipped "
    "and the run would pass without checking anything. Unset it in the CI environment."
)


def test_golden_files_are_not_regenerated_in_ci() -> None:
    """A regeneration flag left set (e.g. in a CI secret or profile) must not pass silently."""
    if IN_CI and REGENERATE:
        pytest.fail(_CI_REGENERATE_MESSAGE)

#: Conclusion codes the scenarios must between them produce (the engine's rules).
REQUIRED_CODES = {
    "process_stable", "process_unstable", "off_center", "excessive_variation",
    "long_term_drift", "one_sided_spec", "zero_variation", "small_sample",
    "few_subgroups", "non_normal", "within_capability_not_assessed",
    "autocorrelated_observations", "spec_margin_tight",
}

#: Code(s) each scenario is named for; checked so a scenario cannot silently drift.
EXPECTED_CODES = {
    "process_stable": {"process_stable", "capability_excellent"},
    "process_unstable": {"process_unstable", "rule_violations_detail"},
    "off_center": {"off_center"},
    "excessive_variation": {"excessive_variation", "spec_margin_tight"},
    "long_term_drift": {"long_term_drift"},
    "one_sided_spec": {"one_sided_spec"},
    "one_sided_lsl": {"one_sided_spec"},
    "zero_variation": {"zero_variation"},
    "small_sample": {"small_sample"},
    "few_subgroups": {"few_subgroups"},
    "non_normal": {"non_normal"},
    "within_capability_not_assessed": {"within_capability_not_assessed", "stability_not_assessed"},
    "autocorrelation_positive": {"autocorrelated_observations"},
    "autocorrelation_negative": {"autocorrelated_observations"},
    "spec_margin_tight": {"spec_margin_tight"},
}


# ---------------------------------------------------------------------------
# What is frozen
# ---------------------------------------------------------------------------
def interpretation_snapshot(name: str) -> dict:
    """Interpretation texts and warnings of one scenario as plain JSON data."""
    outcome = run_scenario(name)
    assert outcome.ok, outcome.error
    interp = outcome.interpretation
    return {
        "headline": interp.headline if interp else None,
        "conclusions": [[c.code, c.text] for c in interp.conclusions] if interp else [],
        "recommendations": [[r.code, r.text] for r in interp.recommendations] if interp else [],
        "outcome_warnings": list(outcome.warnings),
        "capability_warnings": (
            [w.message for w in outcome.capability.warnings] if outcome.capability else []
        ),
    }


def pdf_snapshot(name: str) -> list[str]:
    """PDF story of one scenario (generation time already masked), one item per line."""
    request, cleaning = scenario(name)
    return story_text(run_analysis(request), request, cleaning=cleaning, lang="en")


def _dump(path: Path, data: dict) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.encode("utf-8"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Regeneration (explicit, never in a normal run)
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not REGENERATE, reason="set GOLDEN_REGENERATE=1 to rewrite the golden files")
def test_regenerate_golden_files() -> None:
    if IN_CI:
        pytest.fail(_CI_REGENERATE_MESSAGE)  # and nothing is written
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    _dump(INTERPRETATION_FILE, {name: interpretation_snapshot(name) for name in SCENARIOS})
    _dump(PDF_FILE, {name: pdf_snapshot(name) for name in PDF_SCENARIOS})


# ---------------------------------------------------------------------------
# The scenarios themselves
# ---------------------------------------------------------------------------
class TestScenarios:
    def test_every_required_code_is_produced(self) -> None:
        produced: set[str] = set()
        for name in SCENARIOS:
            outcome = run_scenario(name)
            assert outcome.ok, f"{name}: {outcome.error}"
            if outcome.interpretation:
                produced |= set(outcome.interpretation.conclusion_codes)
        assert REQUIRED_CODES <= produced, sorted(REQUIRED_CODES - produced)

    @pytest.mark.parametrize("name", sorted(EXPECTED_CODES))
    def test_scenario_triggers_its_code(self, name: str) -> None:
        outcome = run_scenario(name)
        assert outcome.ok, outcome.error
        codes = set(outcome.interpretation.conclusion_codes)
        assert EXPECTED_CODES[name] <= codes, (name, sorted(codes))

    def test_spec_margin_tight_without_excessive_variation(self) -> None:
        codes = run_scenario("spec_margin_tight").interpretation.conclusion_codes
        assert "spec_margin_tight" in codes and "excessive_variation" not in codes

    def test_unordered_scenario_has_no_within_capability(self) -> None:
        request = SCENARIOS["within_capability_not_assessed"]()
        assert request.time_ordered is False
        assert run_scenario("within_capability_not_assessed").capability.capability is None

    def test_autocorrelation_scenarios_use_individuals_chart(self) -> None:
        for name in ("autocorrelation_positive", "autocorrelation_negative"):
            assert SCENARIOS[name]().chart_kind.value == "imr"

    def test_no_spec_scenarios_report_in_warnings(self) -> None:
        outcome = run_scenario("no_spec_autocorrelated")
        assert outcome.interpretation is None
        assert any("autocorrelated" in w for w in outcome.warnings)

    def test_pistonrings_is_the_example_file(self) -> None:
        request = SCENARIOS["pistonrings"]()
        assert len(request.values) == 200
        assert request.n_baseline == 25

    @pytest.mark.parametrize("name", sorted(SCENARIOS))
    def test_scenarios_are_deterministic(self, name: str) -> None:
        assert SCENARIOS[name]() == SCENARIOS[name]()


# ---------------------------------------------------------------------------
# Comparison with the golden files
# ---------------------------------------------------------------------------
@_skip_when_regenerating
class TestGoldenFiles:
    def test_interpretation_file_covers_exactly_the_scenarios(self) -> None:
        assert set(_load(INTERPRETATION_FILE)) == set(SCENARIOS)

    def test_pdf_file_covers_exactly_the_pdf_scenarios(self) -> None:
        assert set(_load(PDF_FILE)) == set(PDF_SCENARIOS)

    @pytest.mark.parametrize("name", sorted(SCENARIOS))
    def test_interpretation_matches_golden(self, name: str) -> None:
        golden = _load(INTERPRETATION_FILE)[name]
        assert interpretation_snapshot(name) == golden

    @pytest.mark.parametrize("name", PDF_SCENARIOS)
    def test_pdf_story_matches_golden(self, name: str) -> None:
        golden = _load(PDF_FILE)[name]
        assert pdf_snapshot(name) == golden


# ---------------------------------------------------------------------------
# The clock: the only run-to-run difference is masked, and the test proves it
# ---------------------------------------------------------------------------
def _fake_clock(year: int, minute: int):
    """A stand-in for ``pdf_report.datetime`` whose ``now()`` is a fixed moment."""

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(year, 6, 1, 3, minute, tzinfo=tz)

    return FakeDatetime


class TestStoryClock:
    @pytest.mark.parametrize("name", PDF_SCENARIOS)
    @pytest.mark.parametrize("year,minute", [(2031, 7), (2044, 59)])
    @_skip_when_regenerating
    def test_story_matches_golden_whatever_the_clock_says(
        self, name: str, year: int, minute: int
    ) -> None:
        golden = _load(PDF_FILE)[name]
        with mock.patch.object(pdf_report, "datetime", _fake_clock(year, minute)):
            # The patched clock really is what the report prints (checked on the PDF text).
            request, cleaning = scenario(name)
            outcome = run_analysis(request)
            assert f"{year}-06-01 03:{minute:02d} UTC" in pdf_text(outcome, request, cleaning=cleaning)
            assert story_text(outcome, request, cleaning=cleaning) == golden

    def test_only_the_generated_row_is_masked(self) -> None:
        name = PDF_SCENARIOS[0]
        outcome, request = run_scenario(name), SCENARIOS[name]()
        with mock.patch.object(pdf_report, "datetime", _fake_clock(2031, 7)):
            lines = story_text(outcome, request)
        assert lines.count(f"{GENERATED_LABEL} | {GENERATED_MASK}") == 1
        assert not any("2031" in line for line in lines)
        # Everything else, e.g. the fixed input timestamp, is kept as it is.
        assert "Timestamp | 2026-01-15 08:30" in lines


class TestExcludedRows:
    """Blank, text and non-finite cells are dropped; the report names the original rows."""

    def test_request_keeps_original_row_numbers(self) -> None:
        request = SCENARIOS["excluded_rows"]()
        assert len(request.values) == 60
        assert [i for i in range(64) if i not in request.original_indices] == [3, 17, 18, 41]

    def test_story_has_the_excluded_observations_section(self) -> None:
        request, cleaning = scenario("excluded_rows")
        lines = story_text(run_analysis(request), request, cleaning=cleaning)
        assert "Input rows | 64" in lines
        assert "Observations excluded | 4" in lines
        start = lines.index("Excluded observations")
        assert lines[start + 1 : start + 5] == [
            "• Row 3: Blank or missing value.",
            "• Row 17: Could not be parsed as a number: 'abc'.",
            "• Row 18: Value is infinite (not a valid measurement).",
            "• Row 41: Blank or missing value.",
        ]


class TestStoryText:
    def test_story_is_stable_between_calls(self) -> None:
        name = PDF_SCENARIOS[1]
        outcome, request = run_scenario(name), SCENARIOS[name]()
        assert story_text(outcome, request) == story_text(outcome, request)

    def test_story_has_every_flowable_kind(self) -> None:
        name = PDF_SCENARIOS[0]
        lines = story_text(run_scenario(name), SCENARIOS[name]())
        assert "<image>" in lines and "<pagebreak>" in lines
        assert any(" | " in line for line in lines)


# ---------------------------------------------------------------------------
# pdf_text (pypdf) is not a golden: smoke test only
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PDF_SCENARIOS)
def test_pdf_opens_and_carries_the_characteristic(name: str) -> None:
    request, cleaning = scenario(name)
    outcome = run_analysis(request)
    reader = PdfReader(io.BytesIO(pdf_bytes(outcome, request, cleaning=cleaning)))
    assert len(reader.pages) >= 5
    text = pdf_text(outcome, request, cleaning=cleaning)
    assert CHARACTERISTIC in text
    assert chr(10) not in text and "  " not in text
