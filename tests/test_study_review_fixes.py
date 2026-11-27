"""Fixes from the final review of the study work (decisions F1-F6).

Each class reproduces one finding of the review with an independent
expectation: a unit row under the header (F1), a unit in a tolerance header
(F2), warnings cut off the end of the list (F3), a formula limit without a
stored value (F4), the small-sample note in the summary (F5), and the console
number format and NFC name matching (F6).
"""

from __future__ import annotations

import io

import numpy as np
import pytest
from openpyxl import Workbook

from app.services.study import StudyStatus, run_study
from app.services.study_loader import load_study


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# F1: a unit row under the header
# ---------------------------------------------------------------------------
_K, _N = 25, 5


def _shifted_subgroups() -> np.ndarray:
    """25 subgroups of 5 with clearly different means (as the review's case_unitrow.py)."""
    rng = np.random.RandomState(3)
    means = rng.normal(10.0, 0.02, _K)
    return np.concatenate([rng.normal(m, 0.005, _N) for m in means]).round(4)


def _cp_of_true_subgroups(data: np.ndarray) -> float:
    arr = data.reshape(_K, _N)
    sigma_within = (arr.max(1) - arr.min(1)).mean() / 2.326   # R-bar / d2, n = 5
    return 0.2 / (6 * sigma_within)


def _unit_row_book(second_row: list, *, spec_unit=None, extra_column: bool = False) -> bytes:
    data = _shifted_subgroups()
    header = ["Çap", "Boy"] if extra_column else ["Çap"]
    rows: list[list] = [header, second_row]
    for i, v in enumerate(data):
        rows.append([float(v), 50.0 + 0.01 * (i % 7)] if extra_column else [float(v)])
    specs = [["characteristic", "lsl", "usl", "subgroup_size", "unit"],
             ["Çap", 9.9, 10.1, 5, spec_unit]]
    if extra_column:
        specs.append(["Boy", 49, 51, 5, None])
    return _xlsx({"Data": rows, "Specs": specs})


class TestUnitRow:
    def test_unit_row_is_not_data_and_subgroups_start_after_it(self):
        study_input = load_study(_unit_row_book(["mm"]), "u.xlsx")
        assert study_input.ok, study_input.error
        assert len(study_input.frame) == _K * _N
        assert study_input.frame.attrs["row_numbers"][0] == 3   # physical row of the first reading
        assert any("Row 2" in w and "unit row" in w for w in study_input.warnings)
        result = run_study(study_input.frame, study_input.specs).results[0]
        cap = result.outcome.capability.capability
        assert cap.cp == pytest.approx(_cp_of_true_subgroups(_shifted_subgroups()), rel=1e-9)
        assert result.dropped_subgroups == ()
        assert result.outcome.n_used == _K * _N

    def test_unit_row_gives_the_unit_when_the_specs_have_none(self):
        study_input = load_study(_unit_row_book(["mm", "mm"], extra_column=True), "u.xlsx")
        assert [s.unit for s in study_input.specs] == ["mm", "mm"]

    def test_specs_unit_wins_over_a_different_unit_row(self):
        study_input = load_study(_unit_row_book(["µm"], spec_unit="mm"), "u.xlsx")
        assert study_input.specs[0].unit == "mm"
        assert any("'µm'" in w and "'mm'" in w for w in study_input.warnings)

    def test_same_unit_in_both_places_is_quiet(self):
        study_input = load_study(_unit_row_book(["mm"], spec_unit="mm"), "u.xlsx")
        assert [w for w in study_input.warnings if "unit" in w and "differ" in w] == []

    def test_a_first_row_of_other_text_stays_data_with_a_warning(self):
        # An operator note under the header: not a unit, so it is a data row as before,
        # but the subgroups counted from it may be shifted, and that is said.
        study_input = load_study(_unit_row_book(["Operatör Ali Veli, vardiya 2"]), "u.xlsx")
        assert len(study_input.frame) == _K * _N + 1
        shifted = [w for w in study_input.warnings if "Row 2" in w and "shifted" in w]
        assert len(shifted) == 1
        result = run_study(study_input.frame, study_input.specs).results[0]
        assert result.dropped_subgroups[0] == (0, 4)   # the old behaviour, now not silent

    def test_a_first_row_with_a_number_is_ordinary_data(self):
        study_input = load_study(_unit_row_book(["mm", 50.0], extra_column=True), "u.xlsx")
        assert len(study_input.frame) == _K * _N + 1
        assert not any("unit row" in w or "shifted" in w for w in study_input.warnings)

    def test_a_text_cell_in_the_middle_is_still_excluded_with_a_note(self):
        rows = [["A"]] + [[float(v)] for v in _shifted_subgroups()]
        rows[40] = ["mm"]
        study_input = load_study(_xlsx({"Data": rows, "Specs": [
            ["characteristic", "lsl", "usl", "subgroup_size"], ["A", 9.9, 10.1, 5]]}), "m.xlsx")
        assert len(study_input.frame) == _K * _N
        assert study_input.warnings == ()
        result = run_study(study_input.frame, study_input.specs).results[0]
        assert result.dropped_subgroups == ((35, 39),)

    def test_csv_unit_row(self):
        data = "Çap;Boy\nmm;mm\n" + "".join(
            f"{v};{50 + 0.01 * (i % 7)}\n" for i, v in enumerate(_shifted_subgroups()))
        specs = "characteristic;lsl;usl;n\nÇap;9,9;10,1;5\nBoy;49;51;5\n"
        study_input = load_study(data.encode(), "d.csv", specs_data=specs.encode(),
                                 specs_filename="s.csv")
        assert len(study_input.frame) == _K * _N
        assert [s.unit for s in study_input.specs] == ["mm", "mm"]
        result = run_study(study_input.frame, study_input.specs).results[0]
        assert result.outcome.capability.capability.cp == pytest.approx(
            _cp_of_true_subgroups(_shifted_subgroups()), rel=1e-9)
