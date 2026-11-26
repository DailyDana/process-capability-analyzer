"""Capability study over several characteristics (``app.services.study``).

The study is a thin layer over ``run_analysis``: for each characteristic it
must hand the engine exactly the request a single analysis of that column
would get, so every number in a study is the single-analysis number. The
sameness tests therefore build the expected request on their own, from the raw
column, and compare the outcomes field by field.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.reporting.bundle import ExportMeta
from app.services.analysis import AnalysisRequest, ChartKind, make_spec, run_analysis
from app.services.data_loader import clean_column, load_table
from app.services.reporting import bundle_from_outcome, chart_type_label
from app.services.study import (
    CharacteristicSpec,
    StudyOptions,
    StudyStatus,
    auto_chart,
    run_study,
)
from app.spc.rules import RuleSet
from tests.golden_scenarios import pdf_bytes, scenario

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
PAGE = ROOT / "app" / "ui" / "capability_page.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _example(filename: str) -> list[float]:
    loaded = load_table((EXAMPLES / filename).read_bytes(), filename)
    assert loaded.ok, loaded.error
    return list(loaded.frame["measurement"].tolist())


def _normal(seed: int, mean: float, sd: float, n: int) -> list[float]:
    return [round(float(v), 4) for v in np.random.RandomState(seed).normal(mean, sd, n)]


def _frame(columns: dict[str, list]) -> pd.DataFrame:
    """A wide table; shorter columns are padded with blanks (as a spreadsheet reads)."""
    length = max(len(v) for v in columns.values())
    return pd.DataFrame(
        {name: list(v) + [None] * (length - len(v)) for name, v in columns.items()}, dtype=object
    )


def _padded(raw: list, length: int) -> list:
    return list(raw) + [None] * (length - len(raw))


def _expected_request(
    raw: list,
    *,
    usl=None,
    lsl=None,
    nominal=None,
    unit=None,
    chart: ChartKind,
    n: int,
    options: StudyOptions = StudyOptions(),
) -> AnalysisRequest:
    """The request a single analysis of this raw column gets, built without the study code.

    Aligned subgroups: for subgrouped, time-ordered data the rows are taken in
    blocks of ``n`` by original position; a block is used only when it is full
    and every one of its rows is a valid reading.
    """
    cleaning = clean_column(raw)
    spec, errors, _ = make_spec(usl=usl, lsl=lsl, nominal=nominal, unit=unit)
    assert not errors and spec is not None
    valid = {i: v for i, v in zip(cleaning.used_indices, cleaning.values)}
    if chart is not ChartKind.IMR and options.time_ordered:
        rows: list[int] = []
        for k in range(len(raw) // n):  # only full blocks exist in this loop
            block = list(range(k * n, (k + 1) * n))
            if all(i in valid for i in block):
                rows += block
    else:
        rows = list(cleaning.used_indices)
    return AnalysisRequest(
        values=tuple(float(valid[i]) for i in rows),
        original_indices=tuple(rows),
        spec=spec,
        unit=unit,
        chart_kind=chart,
        subgroup_size=1 if chart is ChartKind.IMR else n,
        rule_set=options.rule_set,
        within_estimator=options.within_estimator,
        time_ordered=options.time_ordered,
        interp_thresholds=options.interp_thresholds,
    )


def _same(a, b) -> bool:
    """Exact equality that also treats NaN as equal to NaN (nested dicts, lists, tuples)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def _violations(outcome) -> list[tuple]:
    return [
        (v.rule_id, v.rule_set, tuple(int(i) for i in v.indices), v.direction)
        for v in outcome.all_violations
    ]


def _assert_same_outcome(actual, expected) -> None:
    """Field-by-field exact equality of two analysis outcomes (dataclass == is not usable)."""
    assert actual.ok and expected.ok
    assert _same(actual.capability.as_dict(), expected.capability.as_dict())
    assert _same(actual.descriptive.as_dict(), expected.descriptive.as_dict())
    for chart in ("location", "dispersion"):
        a, e = getattr(actual.chart_pair, chart), getattr(expected.chart_pair, chart)
        assert (a.center_line, a.ucl, a.lcl) == (e.center_line, e.ucl, e.lcl)
        assert np.array_equal(a.points, e.points)
        assert np.array_equal(a.point_indices, e.point_indices)
    assert _violations(actual) == _violations(expected)
    assert _same(actual.interpretation.as_dict(), expected.interpretation.as_dict())
    assert actual.warnings == expected.warnings
    assert actual.stability == expected.stability
    assert (actual.n_used, actual.n_subgroups, actual.subgroup_size) == (
        expected.n_used, expected.n_subgroups, expected.subgroup_size,
    )


def _with_gaps(values: list, gaps: dict[int, object]) -> list:
    out = list(values)
    for i, cell in gaps.items():
        out[i] = cell
    return out


# ---------------------------------------------------------------------------
# Sameness with run_analysis
# ---------------------------------------------------------------------------
RINGS = _example("pistonrings.csv")                         # 200 readings, subgroups of 5
SAMPLE = _example("sample_measurements.csv")                # 58 individuals
SYNTH_A = _with_gaps(_normal(101, 10.0, 0.3, 150), {7: "", 64: "n/a"})
SYNTH_B = _with_gaps(_normal(102, 25.0, 0.5, 120), {0: None, 33: "inf"})

SAMENESS_SPECS = (
    CharacteristicSpec("Ring diameter", lsl=73.95, usl=74.05, nominal=74.0, unit="mm"),
    CharacteristicSpec("Sample", lsl=8.5, usl=11.5, chart=ChartKind.IMR),
    CharacteristicSpec("Synth A", lsl=9.0, usl=11.0, nominal=10.0, unit="mm", subgroup_size=4),
    CharacteristicSpec("Synth B", lsl=23.0, usl=27.0, unit="N", subgroup_size=10),
)


@pytest.fixture(scope="module")
def sameness_study():
    frame = _frame({"Ring diameter": RINGS, "Sample": SAMPLE, "Synth A": SYNTH_A, "Synth B": SYNTH_B})
    return frame, run_study(frame, SAMENESS_SPECS, source_name="multi.csv")


class TestSameness:
    EXPECTED = {
        "Ring diameter": dict(raw=RINGS, usl=74.05, lsl=73.95, nominal=74.0, unit="mm",
                              chart=ChartKind.XBAR_R, n=5),
        "Sample": dict(raw=SAMPLE, usl=11.5, lsl=8.5, chart=ChartKind.IMR, n=1),
        "Synth A": dict(raw=SYNTH_A, usl=11.0, lsl=9.0, nominal=10.0, unit="mm",
                        chart=ChartKind.XBAR_R, n=4),
        "Synth B": dict(raw=SYNTH_B, usl=27.0, lsl=23.0, unit="N", chart=ChartKind.XBAR_S, n=10),
    }

    @pytest.mark.parametrize("position", range(4))
    def test_outcome_equals_a_direct_run_analysis(self, sameness_study, position: int) -> None:
        frame, study = sameness_study
        result = study.results[position]
        args = dict(self.EXPECTED[result.spec.name])
        raw = _padded(args.pop("raw"), len(frame))
        expected = _expected_request(raw, **args)
        assert result.request == expected
        _assert_same_outcome(result.outcome, run_analysis(expected))

    def test_every_characteristic_was_analysed(self, sameness_study) -> None:
        _, study = sameness_study
        assert study.ok and study.error == ""
        assert [r.spec.name for r in study.results] == [s.name for s in SAMENESS_SPECS]
        assert all(r.outcome.ok and r.bundle is not None for r in study.results)
        assert [r.chart_kind for r in study.results] == [
            ChartKind.XBAR_R, ChartKind.IMR, ChartKind.XBAR_R, ChartKind.XBAR_S,
        ]
        assert [r.subgroup_size for r in study.results] == [5, 1, 4, 10]

    def test_bundle_carries_the_study_metadata(self, sameness_study) -> None:
        _, study = sameness_study
        bundle = study.results[2].bundle
        assert bundle.meta == ExportMeta(characteristic="Synth A", unit="mm", source_file="multi.csv")
        assert study.source_name == "multi.csv" and study.lang == "en"
        assert bundle.methodology.chart_type == "X̄–R"
        assert list(bundle.measurement_indices) == list(study.results[2].request.original_indices)
        assert list(bundle.measurements) == list(study.results[2].request.values)

    def test_options_reach_every_request(self) -> None:
        frame = _frame({"Synth A": SYNTH_A})
        options = StudyOptions(subgroup_size=3, rule_set=RuleSet.WECO, time_ordered=False)
        spec = CharacteristicSpec("Synth A", lsl=9.0, usl=11.0)
        result = run_study(frame, [spec], options).results[0]
        expected = _expected_request(
            SYNTH_A, usl=11.0, lsl=9.0, chart=ChartKind.XBAR_R, n=3, options=options
        )
        assert result.request == expected
        _assert_same_outcome(result.outcome, run_analysis(expected))


class TestPublishedValues:
    def test_piston_rings_phase1_limits_through_the_study(self) -> None:
        # Montgomery, Introduction to Statistical Quality Control, piston-ring inside
        # diameters (Phase I, 25 subgroups of 5): X-bar limits 74.01431 / 73.98804.
        # Same source and tolerance as tests/test_streamlit_app.py
        # (TestExampleData.test_piston_rings_phase1_matches_published_limits) and
        # examples/DATASETS.md.
        frame = _frame({"Inside diameter": _example("pistonrings_phase1.csv")})
        spec = CharacteristicSpec("Inside diameter", lsl=73.95, usl=74.05, nominal=74.0, unit="mm")
        result = run_study(frame, [spec]).results[0]
        assert result.outcome.ok and result.chart_kind is ChartKind.XBAR_R
        assert len(result.request.values) == 125 and result.dropped_subgroups == ()
        assert result.outcome.limits.location_ucl == pytest.approx(74.01431, abs=5e-6)
        assert result.outcome.limits.location_lcl == pytest.approx(73.98804, abs=5e-6)
        assert result.status is StudyStatus.CAPABLE


# ---------------------------------------------------------------------------
# Each column is cleaned on its own; aligned subgroups
# ---------------------------------------------------------------------------
GAPPY_A = _with_gaps(_normal(201, 10.0, 0.2, 40), {3: "", 12: "abc"})
GAPPY_B = _with_gaps(_normal(202, 20.0, 0.2, 40), {27: None})


@pytest.fixture(scope="module")
def gappy_study():
    frame = _frame({"A": GAPPY_A, "B": GAPPY_B})
    specs = [CharacteristicSpec("A", lsl=9.0, usl=11.0), CharacteristicSpec("B", lsl=19.0, usl=21.0)]
    return run_study(frame, specs)


class TestSeparateCleaning:
    A = GAPPY_A

    @pytest.fixture
    def study(self, gappy_study):
        return gappy_study

    def test_each_column_keeps_its_own_rows(self, study) -> None:
        a, b = study.results
        assert [i for i in range(40) if i not in a.cleaning.used_indices] == [3, 12]
        assert [i for i in range(40) if i not in b.cleaning.used_indices] == [27]

    def test_incomplete_blocks_are_left_out_whole(self, study) -> None:
        a, b = study.results
        assert a.dropped_subgroups == ((0, 4), (10, 14))
        assert b.dropped_subgroups == ((25, 29),)
        assert a.request.original_indices == tuple(i for i in range(40) if not (i < 5 or 10 <= i < 15))
        assert b.request.original_indices == tuple(i for i in range(40) if not 25 <= i < 30)

    def test_subgroup_boundaries_stay_the_original_blocks(self, study) -> None:
        a, b = study.results
        # Each X-bar point is labelled with the first original row of its subgroup.
        assert list(a.outcome.chart_pair.location.point_indices) == [5, 15, 20, 25, 30, 35]
        assert list(b.outcome.chart_pair.location.point_indices) == [0, 5, 10, 15, 20, 30, 35]
        # And it is the mean of exactly that block of the sheet.
        rows = [float(v) for v in self.A[15:20]]
        assert a.outcome.chart_pair.location.points[1] == pytest.approx(sum(rows) / 5, abs=1e-12)

    def test_report_explains_the_left_out_rows(self, study) -> None:
        a = study.results[0]
        notes = a.bundle.methodology.exclusion_notes
        assert notes == (
            "Row 3: Blank or missing value.",
            "Row 12: Could not be parsed as a number: 'abc'.",
            "Rows 0-4: subgroup excluded because it was incomplete.",
            "Rows 10-14: subgroup excluded because it was incomplete.",
        )
        meth = a.bundle.methodology
        assert (meth.n_input_rows, meth.n_used, meth.n_excluded) == (40, 30, 10)
        assert list(a.bundle.measurement_indices) == list(a.request.original_indices)

    def test_incomplete_last_block_is_left_out(self) -> None:
        values = _normal(203, 10.0, 0.2, 43)
        result = run_study(_frame({"C": values}), [CharacteristicSpec("C", lsl=9.0, usl=11.0)]).results[0]
        assert result.dropped_subgroups == ((40, 42),)
        assert len(result.request.values) == 40
        assert not any("trailing" in w.lower() for w in result.outcome.warnings)

    def test_individuals_violations_cite_original_rows(self) -> None:
        values = _with_gaps(_normal(204, 10.0, 0.2, 60), {5: "", 6: None, 30: 14.0})
        spec = CharacteristicSpec("D", lsl=8.0, usl=16.0, subgroup_size=1)
        result = run_study(_frame({"D": values}), [spec]).results[0]
        assert result.chart_kind is ChartKind.IMR and result.dropped_subgroups == ()
        assert result.request.original_indices == tuple(i for i in range(60) if i not in (5, 6))
        beyond = [v for v in result.outcome.location_eval.violations if 30 in v.indices]
        assert beyond, "the outlier at original row 30 is reported at row 30"
        assert result.status is StudyStatus.UNSTABLE

    def test_unordered_data_are_not_blocked(self) -> None:
        frame = _frame({"A": self.A})
        result = run_study(
            frame, [CharacteristicSpec("A", lsl=9.0, usl=11.0)], StudyOptions(time_ordered=False)
        ).results[0]
        assert result.dropped_subgroups == ()
        assert result.request.original_indices == result.cleaning.used_indices

    def test_pandas_missing_marker_is_a_blank(self) -> None:
        values = pd.array([10.0, 10.1, None, 9.9] * 10, dtype="Float64")
        frame = pd.DataFrame({"E": values})
        result = run_study(frame, [CharacteristicSpec("E", lsl=9.0, usl=11.0, subgroup_size=1)]).results[0]
        assert {r.status.value for r in result.cleaning.excluded} == {"missing"}


# ---------------------------------------------------------------------------
# Status and ranking
# ---------------------------------------------------------------------------
def _unstable() -> list[float]:
    values = _normal(42, 10.0, 0.4, 100)
    values[50] = 14.0
    return values


STATUS_COLUMNS = {
    "Capable": _normal(42, 10.0, 0.4, 100),          # Cpk ~ 1.6 on 8..12
    "Marginal": _normal(43, 10.0, 0.29, 100),        # Cpk ~ 1.1 on 9..11
    "Not capable wide": _normal(10, 10.0, 0.5, 100),  # Cpk ~ 0.65 on 9..11
    "Not capable worse": _normal(13, 10.0, 0.9, 100),  # Cpk ~ 0.35 on 9..11
    "Unstable": _unstable(),
    "Flat": [10.0] * 100,
}
STATUS_SPECS = (
    CharacteristicSpec("Capable", lsl=8.0, usl=12.0),
    CharacteristicSpec("Marginal", lsl=9.0, usl=11.0),
    CharacteristicSpec("Not capable wide", lsl=9.0, usl=11.0),
    CharacteristicSpec("Ghost", lsl=9.0, usl=11.0),
    CharacteristicSpec("Unstable", lsl=8.0, usl=12.0),
    CharacteristicSpec("Not capable worse", lsl=9.0, usl=11.0),
    CharacteristicSpec("Flat", lsl=8.0, usl=12.0),
)


@pytest.fixture(scope="module")
def status_study():
    return run_study(_frame(STATUS_COLUMNS), STATUS_SPECS)


class TestStatus:
    def _by_name(self, study, name):
        return next(r for r in study.results if r.spec.name == name)

    def test_preconditions_of_the_data(self, status_study) -> None:
        for name in ("Capable", "Marginal", "Not capable wide", "Not capable worse"):
            assert self._by_name(status_study, name).outcome.stability.is_stable, name
        assert not self._by_name(status_study, "Unstable").outcome.stability.is_stable
        assert 1.0 <= self._by_name(status_study, "Marginal").governing_index < 1.33
        assert self._by_name(status_study, "Capable").governing_index >= 1.33

    def test_every_status(self, status_study) -> None:
        assert {r.spec.name: r.status for r in status_study.results} == {
            "Capable": StudyStatus.CAPABLE,
            "Marginal": StudyStatus.MARGINAL,
            "Not capable wide": StudyStatus.NOT_CAPABLE,
            "Ghost": StudyStatus.FAILED,
            "Unstable": StudyStatus.UNSTABLE,
            "Not capable worse": StudyStatus.NOT_CAPABLE,
            "Flat": StudyStatus.INDETERMINATE,
        }

    def test_governing_index_is_the_smaller_of_cpk_and_ppk(self, status_study) -> None:
        r = self._by_name(status_study, "Marginal")
        cap = r.outcome.capability
        assert r.governing_index == min(cap.capability.cpk, cap.performance.cpk)

    def test_zero_variation_is_indeterminate_not_capable(self, status_study) -> None:
        flat = self._by_name(status_study, "Flat")
        assert flat.outcome.ok and flat.governing_index is None
        assert not math.isfinite(flat.outcome.capability.performance.cpk)
        assert flat.bundle is not None

    def test_ranked_worst_first(self, status_study) -> None:
        names = [status_study.results[i].spec.name for i in status_study.ranked]
        assert names == [
            "Ghost", "Flat", "Unstable", "Not capable worse", "Not capable wide", "Marginal", "Capable",
        ]
        statuses = [status_study.results[i].status for i in status_study.ranked]
        assert statuses == sorted(statuses, key=list(StudyStatus).index)

    def test_ties_keep_the_specification_order(self) -> None:
        frame = _frame({"X": [10.0] * 40, "Y": [10.0] * 40})
        specs = [
            CharacteristicSpec("Missing 1", lsl=1.0, usl=2.0),
            CharacteristicSpec("Y", lsl=8.0, usl=12.0),
            CharacteristicSpec("X", lsl=8.0, usl=12.0),
            CharacteristicSpec("Missing 2", lsl=1.0, usl=2.0),
        ]
        assert run_study(frame, specs).ranked == (0, 3, 1, 2)

    def test_custom_thresholds_move_the_bands(self) -> None:
        frame = _frame({"Marginal": STATUS_COLUMNS["Marginal"]})
        spec = CharacteristicSpec("Marginal", lsl=9.0, usl=11.0)
        from app.interpret.thresholds import InterpretationThresholds

        loose = StudyOptions(interp_thresholds=InterpretationThresholds(
            marginal_min=0.5, capable_min=1.0, excellent_min=1.5))
        assert run_study(frame, [spec], loose).results[0].status is StudyStatus.CAPABLE


# ---------------------------------------------------------------------------
# Error paths: never an exception
# ---------------------------------------------------------------------------
class TestErrorPaths:
    FRAME = _frame({"A": _normal(301, 10.0, 0.2, 50), " B ": _normal(302, 5.0, 0.1, 50), 7: [1.0] * 50})

    def _one(self, spec: CharacteristicSpec):
        study = run_study(self.FRAME, [spec])
        return study, study.results[0]

    def test_missing_column(self) -> None:
        study, r = self._one(CharacteristicSpec("Z", lsl=1.0, usl=2.0))
        assert r.status is StudyStatus.FAILED and r.request is None and r.bundle is None
        assert r.outcome.error == "Column 'Z' was not found in the data."
        assert not study.ok and study.error

    def test_lsl_not_below_usl(self) -> None:
        _, r = self._one(CharacteristicSpec("A", lsl=11.0, usl=9.0))
        assert r.status is StudyStatus.FAILED and r.request is None
        assert r.outcome.error

    def test_no_limits(self) -> None:
        _, r = self._one(CharacteristicSpec("A", nominal=10.0))
        assert r.status is StudyStatus.FAILED and r.request is None
        assert "LSL" in r.outcome.error and "USL" in r.outcome.error

    def test_loader_error_is_passed_through(self) -> None:
        _, r = self._one(CharacteristicSpec("A", lsl=9.0, usl=11.0, error="Row 4: LSL is not a number."))
        assert r.status is StudyStatus.FAILED and r.outcome.error == "Row 4: LSL is not a number."

    def test_duplicate_name(self) -> None:
        specs = [CharacteristicSpec("A", lsl=9.0, usl=11.0), CharacteristicSpec(" A", lsl=9.0, usl=11.0)]
        study = run_study(self.FRAME, specs)
        assert study.ok
        assert study.results[0].status is not StudyStatus.FAILED
        assert study.results[1].status is StudyStatus.FAILED
        assert study.results[1].outcome.error == "Duplicate characteristic 'A'."

    def test_empty_specs(self) -> None:
        study = run_study(self.FRAME, [])
        assert not study.ok and study.error and study.results == () and study.ranked == ()

    def test_single_characteristic(self) -> None:
        study = run_study(self.FRAME, [CharacteristicSpec("A", lsl=9.0, usl=11.0)])
        assert study.ok and len(study.results) == 1 and study.ranked == (0,)

    def test_nothing_analysable_still_reports_each_one(self) -> None:
        specs = [CharacteristicSpec("Z", lsl=1.0, usl=2.0), CharacteristicSpec("A")]
        study = run_study(self.FRAME, specs)
        assert not study.ok and len(study.results) == 2
        assert all(r.status is StudyStatus.FAILED for r in study.results)

    def test_engine_failure_is_failed(self) -> None:
        frame = _frame({"Short": [10.0, None, None, None, None, None]})
        r = run_study(frame, [CharacteristicSpec("Short", lsl=9.0, usl=11.0, subgroup_size=1)]).results[0]
        assert r.status is StudyStatus.FAILED and r.request is not None and r.bundle is None
        assert not r.outcome.ok and r.outcome.error

    def test_bad_subgroup_size(self) -> None:
        _, r = self._one(CharacteristicSpec("A", lsl=9.0, usl=11.0, subgroup_size=0))
        assert r.status is StudyStatus.FAILED and r.request is None and r.outcome.error

    def test_headers_are_matched_after_strip_and_as_text(self) -> None:
        study = run_study(
            self.FRAME, [CharacteristicSpec("B", lsl=4.0, usl=6.0), CharacteristicSpec("7", lsl=0.0, usl=2.0)]
        )
        assert [r.outcome.ok for r in study.results] == [True, True]

    def test_unspecified_columns_are_listed(self) -> None:
        study = run_study(self.FRAME, [CharacteristicSpec("A", lsl=9.0, usl=11.0)])
        assert study.unspecified_columns == ("B", "7")


# ---------------------------------------------------------------------------
# Chart choice and label
# ---------------------------------------------------------------------------
class TestChart:
    def test_auto_chart(self) -> None:
        assert auto_chart(1) is ChartKind.IMR
        for n in range(2, 9):
            assert auto_chart(n) is ChartKind.XBAR_R
        assert auto_chart(9) is ChartKind.XBAR_S and auto_chart(25) is ChartKind.XBAR_S

    def test_auto_chart_refuses_nonpositive(self) -> None:
        with pytest.raises(ValueError):
            auto_chart(0)

    def test_explicit_chart_wins(self) -> None:
        frame = _frame({"A": _normal(401, 10.0, 0.2, 60)})
        specs = [
            CharacteristicSpec("A", lsl=9.0, usl=11.0, subgroup_size=5, chart=ChartKind.XBAR_S),
        ]
        r = run_study(frame, specs).results[0]
        assert r.chart_kind is ChartKind.XBAR_S and r.request.chart_kind is ChartKind.XBAR_S

    def test_individuals_chart_reads_individuals(self) -> None:
        frame = _frame({"A": _with_gaps(_normal(402, 10.0, 0.2, 60), {2: ""})})
        r = run_study(frame, [CharacteristicSpec("A", lsl=9.0, usl=11.0, chart=ChartKind.IMR)]).results[0]
        assert r.subgroup_size == 1 and r.request.subgroup_size == 1 and r.dropped_subgroups == ()
        assert len(r.request.values) == 59

    @staticmethod
    def _page_chart_labels() -> dict[ChartKind, str]:
        """``CHART_LABELS`` of the capability page, read from its source (importing runs the page)."""
        tree = ast.parse(PAGE.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CHART_LABELS" for t in node.targets
            ):
                return {ChartKind[v.attr]: k.value for k, v in zip(node.value.keys, node.value.values)}
        raise AssertionError("CHART_LABELS not found in the capability page")

    def test_label_is_the_page_label(self) -> None:
        labels = self._page_chart_labels()
        assert set(labels) == set(ChartKind)
        for kind, label in labels.items():
            assert chart_type_label(kind) == label.split()[0]
        assert chart_type_label(ChartKind.XBAR_R) == "X̄–R"


# ---------------------------------------------------------------------------
# The bundle helper (the page's section 8)
# ---------------------------------------------------------------------------
class TestBundleHelper:
    def test_needs_capability_and_interpretation(self) -> None:
        cleaning = clean_column(_normal(501, 10.0, 0.2, 30))
        outcome = run_analysis(AnalysisRequest(values=tuple(cleaning.values), chart_kind=ChartKind.IMR))
        assert outcome.ok and outcome.capability is None
        with pytest.raises(ValueError):
            bundle_from_outcome(
                outcome, meta=ExportMeta(), values=cleaning.values, cleaning=cleaning,
                chart_kind=ChartKind.IMR, rule_set=RuleSet.NELSON,
            )

    def test_values_must_match_the_rows(self) -> None:
        request, cleaning = scenario("excluded_rows")
        outcome = run_analysis(request)
        with pytest.raises(ValueError):
            bundle_from_outcome(
                outcome, meta=ExportMeta(), values=request.values[:-1], cleaning=cleaning,
                chart_kind=request.chart_kind, rule_set=request.rule_set,
            )

    def test_page_bundle_without_dropped_blocks(self) -> None:
        request, cleaning = scenario("excluded_rows")
        bundle = bundle_from_outcome(
            run_analysis(request), meta=ExportMeta(), values=request.values, cleaning=cleaning,
            chart_kind=request.chart_kind, rule_set=request.rule_set,
        )
        meth = bundle.methodology
        assert list(bundle.measurement_indices) == list(cleaning.used_indices)
        assert (meth.n_input_rows, meth.n_excluded) == (64, 4)
        assert meth.exclusion_notes[0] == "Row 3: Blank or missing value."

    def test_golden_helper_wants_the_cleaning_when_rows_were_excluded(self) -> None:
        request, _ = scenario("excluded_rows")
        with pytest.raises(ValueError, match="cleaning"):
            pdf_bytes(run_analysis(request), request)
