"""Fixes from the final review of the study work (decisions F1-F6).

Each class reproduces one finding of the review with an independent
expectation: a unit row under the header (F1), a unit in a tolerance header
(F2), warnings cut off the end of the list (F3), a formula limit without a
stored value (F4), the small-sample note in the summary (F5), and the console
number format and NFC name matching (F6).
"""

from __future__ import annotations

import io
import os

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


# ---------------------------------------------------------------------------
# F2: a unit in a tolerance header
# ---------------------------------------------------------------------------
def _tol_study(spec_header: str, spec_row: str, data_header: str = "Çap", unit_row: str = ""):
    vals = np.random.RandomState(4).normal(25.0, 0.004, 50)
    data = data_header + "\n" + (unit_row + "\n" if unit_row else "") + "".join(
        f"{v:.4f}\n" for v in vals)
    study_input = load_study(data.encode(), "d.csv", specs_data=(spec_header + "\n" + spec_row
                                                                  + "\n").encode(),
                             specs_filename="s.csv")
    assert study_input.ok, study_input.error
    return study_input, run_study(study_input.frame, study_input.specs).results[0]


class TestToleranceUnit:
    def test_micrometre_tolerance_is_converted_to_the_unit_of_the_characteristic(self):
        si, r = _tol_study("characteristic;nominal;Tolerans (µm);Birim;n", "Çap;25;12;mm;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        converted = [w for w in si.warnings if "converted" in w]
        assert len(converted) == 1 and "12 µm" in converted[0] and "0.012 mm" in converted[0]
        assert r.status is not StudyStatus.CAPABLE   # Cpk is about 1, not 854

    def test_um_spelling(self):
        _, r = _tol_study("characteristic;nominal;Tol (um);unit;n", "Çap;25;12;mm;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))

    def test_same_unit_is_unchanged_and_quiet(self):
        si, r = _tol_study("characteristic;nominal;± (mm);unit;n", "Çap;25;0,012;mm;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        assert si.warnings == ()

    def test_no_unit_for_the_characteristic_is_not_analysed(self):
        si, r = _tol_study("characteristic;nominal;Tolerans (µm);n", "Çap;25;12;1")
        assert r.status is StudyStatus.FAILED
        assert "µm" in r.outcome.error and "unit" in r.outcome.error
        assert r.spec.lsl is None and r.spec.usl is None

    def test_unknown_conversion_is_not_analysed(self):
        _, r = _tol_study("characteristic;nominal;Tolerance (in);unit;n", "Çap;25;0,0005;mm;1")
        assert r.status is StudyStatus.FAILED
        assert "'in'" in r.outcome.error and "'mm'" in r.outcome.error

    def test_separate_plus_and_minus_columns_in_different_units(self):
        si, r = _tol_study("characteristic;nominal;Üst Tolerans (µm);Alt Tolerans (mm);unit;n",
                           "Çap;25;12;-0,01;mm;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.99), pytest.approx(25.012))
        assert len([w for w in si.warnings if "converted" in w]) == 1

    def test_unit_row_of_the_data_gives_the_unit(self):
        _, r = _tol_study("characteristic;nominal;Tolerans (µm);n", "Çap;25;12;1", unit_row="mm")
        assert r.spec.unit == "mm"
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))

    @pytest.mark.parametrize("header", ["Tol (%)", "Tolerans (‰)", "Tolerance (ppm)"])
    def test_relative_tolerance_is_not_read_as_a_deviation(self, header):
        _, r = _tol_study(f"characteristic;nominal;{header};unit;n", "Çap;25;1;mm;1")
        assert r.status is StudyStatus.FAILED
        assert "relative" in r.outcome.error

    def test_relative_tolerance_also_with_a_percent_unit(self):
        _, r = _tol_study("characteristic;nominal;Tol (%);unit;n", "Çap;25;1;%;1")
        assert r.status is StudyStatus.FAILED

    def test_nominal_header_unit_is_the_unit_when_the_unit_column_is_empty(self):
        _, r = _tol_study("characteristic;Nominal (mm);Tolerans (µm);n", "Çap;25;12;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))

    def test_nominal_in_another_unit_than_the_characteristic(self):
        si, r = _tol_study("characteristic;Nominal (µm);Tol (µm);unit;n", "Çap;25000;12;mm;1")
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        assert r.spec.nominal == pytest.approx(25.0)


# ---------------------------------------------------------------------------
# F3: the order warnings are cut in
# ---------------------------------------------------------------------------
_SCALE = "more than 100 times beyond"


def _many_warnings_book(n_unknown: int, header_length: int = 12) -> bytes:
    """A scale problem (B is 750 times its USL) behind many unrecognised spec columns."""
    rng = np.random.RandomState(9)
    data = [["A", "B"]] + [[float(rng.normal(10, 0.01)), float(rng.normal(1500, 1))]
                           for _ in range(30)]
    unknown = [f"Bilinmeyen{i}".ljust(header_length, "x") for i in range(n_unknown)]
    specs = [["characteristic", "lsl", "usl", "n"] + unknown, ["A", 9.9, 10.1, 1], ["B", 1, 2, 1]]
    return _xlsx({"Data": data, "Specs": specs})


class TestWarningOrder:
    def test_scale_warning_comes_before_header_notes(self):
        si = load_study(_many_warnings_book(205), "w.xlsx")
        assert _SCALE in si.warnings[0]
        assert len(si.warnings) == 206

    def test_order_of_kinds(self):
        from app.services.study_loader import parse_specs  # noqa: F401 - public API unchanged
        si = load_study(_many_warnings_book(3), "w.xlsx")
        kinds = ["scale" if _SCALE in w else "header" for w in si.warnings]
        assert kinds == ["scale", "header", "header", "header"]

    @pytest.mark.parametrize("n_unknown,length", [(205, 12), (120, 250)])
    def test_pdf_keeps_the_scale_warning_when_it_cuts(self, n_unknown, length):
        from app.reporting.study_pdf import listed_warnings
        si = load_study(_many_warnings_book(n_unknown, length), "w.xlsx")
        shown, hidden = listed_warnings(si.warnings)
        assert hidden > 0 and len(shown) + hidden == len(si.warnings)
        assert _SCALE in shown[0]


class TestConsoleWarningCut:
    def _run(self, tmp_path, capsys, n_unknown, length=12):
        from app.cli import main
        book = tmp_path / "w.xlsx"
        book.write_bytes(_many_warnings_book(n_unknown, length))
        code = main(["study", str(book), "--out", str(tmp_path / "r.pdf"), "--quiet"])
        return code, capsys.readouterr().err

    def test_console_shows_the_scale_warning_first(self, tmp_path, capsys):
        _, err = self._run(tmp_path, capsys, 30)
        lines = [l for l in err.splitlines() if l.startswith("warning:")]
        assert _SCALE in lines[0]
        assert lines[-1] == "warning: … and 11 more; see the report."

    def test_console_does_not_send_to_the_report_when_it_cuts_too(self, tmp_path, capsys):
        _, err = self._run(tmp_path, capsys, 205)
        last = [l for l in err.splitlines() if l.startswith("warning:")][-1]
        assert "see the report" not in last
        assert "186 more" in last and "6 of them are not in the report either" in last


# ---------------------------------------------------------------------------
# F4: a formula limit without a stored value
# ---------------------------------------------------------------------------
def _formula_specs(usl, *, text_cell: bool = False) -> list[list]:
    return [["characteristic", "lsl", "usl", "n", "unit"], ["A", 9.9, usl, 1, "mm"]]


def _formula_data() -> list[list]:
    rng = np.random.RandomState(9)
    return [["A"]] + [[float(rng.normal(10.05, 0.01))] for _ in range(30)]


def _with_cached_value(blob: bytes, value: str) -> bytes:
    """Add the stored result Excel would have written to every formula of the workbook."""
    import re
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            content = src.read(info.filename)
            if info.filename.startswith("xl/worksheets/"):
                content = re.sub(rb"(<f>[^<]*</f>)(<v>\s*</v>|<v/>)?", rb"\1<v>" + value.encode()
                                 + rb"</v>", content)
            dst.writestr(info, content)
    return out.getvalue()


class TestUnsavedFormula:
    def _check_failed(self, si):
        assert si.ok, si.error
        spec = si.specs[0]
        assert spec.error and "formula" in spec.error and "save" in spec.error
        assert "=10" not in spec.error   # the formula itself is not echoed
        result = run_study(si.frame, si.specs).results[0]
        assert result.status is StudyStatus.FAILED
        assert any("formula" in w for w in si.warnings[:1])   # ranked with the limit problems

    def test_specs_sheet_of_the_data_workbook(self):
        blob = _xlsx({"Data": _formula_data(), "Specs": _formula_specs("=10+0.1")})
        self._check_failed(load_study(blob, "f.xlsx"))

    def test_separate_specs_workbook(self):
        data = _xlsx({"Data": _formula_data()})
        specs = _xlsx({"Specs": _formula_specs("=10+0.1")})
        self._check_failed(load_study(data, "d.xlsx", specs_data=specs, specs_filename="s.xlsx"))

    def test_formula_with_a_stored_value_is_read(self):
        blob = _with_cached_value(
            _xlsx({"Data": _formula_data(), "Specs": _formula_specs("=10+0.1")}), "10.1")
        si = load_study(blob, "f.xlsx")
        assert si.specs[0].error is None and si.specs[0].usl == pytest.approx(10.1)

    def test_text_that_starts_with_an_equals_sign_is_not_a_formula(self):
        book = Workbook()
        book.remove(book.active)
        data = book.create_sheet("Data")
        for row in _formula_data():
            data.append(row)
        specs = book.create_sheet("Specs")
        for row in _formula_specs(10.1):
            specs.append(row)
        specs["F1"] = "note"
        specs["F2"] = "=see drawing"
        specs["F2"].data_type = "s"
        buffer = io.BytesIO()
        book.save(buffer)
        si = load_study(buffer.getvalue(), "t.xlsx")
        assert si.specs[0].error is None and si.specs[0].usl == 10.1

    def test_the_second_read_goes_through_the_same_limits(self, monkeypatch):
        """The formula read of the Specs sheet uses the guarded reader (zip size, cells, rows,
        columns), and only the Specs sheet is read again."""
        from app.services import study_loader
        blob = _xlsx({"Data": _formula_data(), "Specs": _formula_specs("=10+0.1")})
        calls, opened = [], []
        grid, open_book = study_loader._excel_grid, study_loader._open_workbook

        def counting_grid(book, sheet, label, **kwargs):
            calls.append(sheet)
            return grid(book, sheet, label, **kwargs)

        def counting_open(raw, label, **kwargs):
            opened.append(kwargs)
            return open_book(raw, label, **kwargs)

        monkeypatch.setattr(study_loader, "_excel_grid", counting_grid)
        monkeypatch.setattr(study_loader, "_open_workbook", counting_open)
        load_study(blob, "f.xlsx")
        assert calls == ["Data", "Specs", "Specs"]
        assert opened == [{}, {"formulas": True}]
        monkeypatch.setattr(study_loader, "MAX_COLUMNS", 4)   # the Specs sheet has 5 columns
        si = load_study(blob, "f.xlsx")
        assert not si.ok and "more than 4 columns" in si.error


# ---------------------------------------------------------------------------
# F5: small sample in the summary; F6: console numbers, NFC names
# ---------------------------------------------------------------------------
import unicodedata  # noqa: E402

import pandas as pd  # noqa: E402

from app.reporting.study_pdf import summary_rows, summary_table  # noqa: E402
from app.services.study import CharacteristicSpec  # noqa: E402


class TestSmallSampleNote:
    def test_small_sample_is_noted_in_the_summary(self):
        frame = pd.DataFrame({"A": [10.0, 10.02] + [np.nan] * 38,
                              "B": list(np.random.RandomState(1).normal(10, 0.01, 40))})
        specs = [CharacteristicSpec("A", lsl=9.9, usl=10.1, subgroup_size=1),
                 CharacteristicSpec("B", lsl=9.9, usl=10.1, subgroup_size=1)]
        study = run_study(frame, specs)
        rows = {r["name"]: r for r in summary_rows(study)}
        assert rows["A"]["note"] == "small sample (n = 2)"
        assert rows["A"]["status"] == study.results[0].status.value   # status unchanged
        assert rows["B"]["note"] == ""
        header, table = summary_table(study)
        assert any("small sample (n = 2)" in row[11] for row in table)

    def test_small_sample_note_joins_the_subgroup_note(self):
        values = list(np.random.RandomState(2).normal(10, 0.01, 22))
        frame = pd.DataFrame({"A": values})
        study = run_study(frame, [CharacteristicSpec("A", lsl=9.9, usl=10.1, subgroup_size=5)])
        (row,) = summary_rows(study)
        assert row["note"] == "1 incomplete subgroup left out; small sample (n = 20)"


class TestConsoleNumbersAndNames:
    def test_console_table_has_no_thousands_separator(self):
        frame = pd.DataFrame({"A": list(np.random.RandomState(3).normal(100.0, 0.001, 40))})
        study = run_study(frame, [CharacteristicSpec("A", lsl=9.9, usl=10.1, subgroup_size=1)])
        _, (row,) = summary_table(study)
        assert "," not in "".join(row[6:10])
        assert row[7].startswith("-") and float(row[7]) < -1000

    def test_decomposed_name_matches_the_column(self):
        nfd = unicodedata.normalize("NFD", "Çap ğ")
        assert nfd != "Çap ğ"
        frame = pd.DataFrame({"Çap ğ": list(np.random.RandomState(4).normal(10, 0.01, 40))})
        study = run_study(frame, [CharacteristicSpec(nfd, lsl=9.9, usl=10.1, subgroup_size=1)])
        assert study.results[0].status is not StudyStatus.FAILED
        assert study.unspecified_columns == ()

    def test_decomposed_column_name_through_the_loader(self):
        nfd = unicodedata.normalize("NFD", "Çap")
        data = f"{nfd}\nmm\n" + "".join(
            f"{v:.4f}\n" for v in np.random.RandomState(5).normal(10, 0.01, 40))
        si = load_study(data.encode(), "d.csv", specs_data="characteristic;lsl;usl;n\nÇap;9,9;10,1;1\n"
                        .encode(), specs_filename="s.csv")
        assert si.specs[0].unit == "mm"
        study = run_study(si.frame, si.specs)
        assert study.results[0].status is not StudyStatus.FAILED


# ---------------------------------------------------------------------------
# Second review (G2-G8)
# ---------------------------------------------------------------------------
from app.services import study_loader  # noqa: E402
from app.services.study_loader import parse_specs  # noqa: E402

_VALUES = np.random.RandomState(1).normal(10, 0.01, 40)
_DATA = ("A\n" + "".join(f"{v:.4f}\n" for v in _VALUES)).encode()


def _with_specs(text: str):
    return load_study(_DATA, "d.csv", specs_data=text.encode(), specs_filename="s.csv")


class TestSequenceColumnIsNotSubgroupSize:
    @pytest.mark.parametrize("header", ["N°", "N.", "N#", "No", "Nr", "N (sıra)", "N:", "N (no)"])
    def test_sequence_headers_are_not_recognised(self, header):
        assert study_loader._map_header(header) is None

    @pytest.mark.parametrize("header", ["n", "N", " n ", "n (adet)", "n (-)", "Subgroup Size",
                                        "Alt grup", "altgrup"])
    def test_subgroup_size_headers(self, header):
        assert study_loader._map_header(header) == "subgroup_size"

    def test_real_subgroup_size_column_is_kept(self):
        si = _with_specs("N°;characteristic;lsl;usl;Subgroup Size\n1;A;9,9;10,1;5\n")
        assert si.specs[0].subgroup_size == 5
        assert any("'N°'" in w and "not recognised" in w for w in si.warnings)
        assert not any("repeats" in w for w in si.warnings)


class TestExplicitPlusOnTheLowerTolerance:
    @pytest.mark.parametrize("cell", ["+0,02", '"+0,02"'])
    def test_explicit_plus_in_text_gives_no_limits(self, cell):
        si = _with_specs(f"characteristic;nominal;Üst Tolerans;Alt Tolerans;n\nA;10;+0,05;{cell};1\n")
        spec = si.specs[0]
        assert spec.error and "plus sign" in spec.error and "LSL" in spec.error
        assert run_study(si.frame, si.specs).results[0].status is StudyStatus.FAILED

    def test_excel_number_keeps_todays_reading(self):
        data = _xlsx({"Data": [["A"]] + [[float(v)] for v in _VALUES],
                      "Specs": [["characteristic", "nominal", "tol_plus", "tol_minus", "n"],
                                ["A", 10, 0.05, 0.02, 1]]})
        si = load_study(data, "d.xlsx")
        assert si.specs[0].error is None
        assert (si.specs[0].lsl, si.specs[0].usl) == (pytest.approx(9.98), pytest.approx(10.05))

    def test_plain_minus_and_plain_positive_are_unchanged(self):
        si = _with_specs("characteristic;nominal;tol_plus;tol_minus;n\nA;10;0,05;-0,02;1\nB;10;0,05;0,02;1\n")
        assert [(s.lsl, s.usl) for s in si.specs] == [
            (pytest.approx(9.98), pytest.approx(10.05)), (pytest.approx(9.98), pytest.approx(10.05))]


class TestDelimiterAndBlankFirstLine:
    def test_ragged_fallback_needs_the_separator_in_the_data(self):
        si = load_study("Çap, mm\n10.1\n10.2\n10.3\n".encode(), "d.csv",
                        specs_data="characteristic;lsl;usl;n\nÇap, mm;10;11;1\n".encode(),
                        specs_filename="s.csv")
        assert list(si.frame.columns) == ["Çap, mm"]
        assert si.frame["Çap, mm"].tolist() == [10.1, 10.2, 10.3]

    def test_ragged_fallback_takes_the_separator_of_the_data_rows(self):
        si = load_study(b"A;1,B,C\n10.1,20.1,30.1\n10.2,20.2,30.2\n", "d.csv",
                        specs_data=b"characteristic;lsl;usl;n\nB;20;21;1\n", specs_filename="s.csv")
        assert list(si.frame.columns) == ["A;1", "B", "C"]

    def test_blank_first_line_does_not_fix_the_width(self):
        si = load_study(b" \nA,B\n10.1,20.1\n10.2,20.2\n", "d.csv",
                        specs_data=b"characteristic;lsl;usl;n\nA;10;11;1\n", specs_filename="s.csv")
        assert si.ok, si.error
        assert list(si.frame.columns) == ["A", "B"]
        assert si.frame.attrs["row_numbers"] == [3, 4]


class TestWarningsThatWereDropped:
    def test_specification_file_notes_reach_the_warnings(self):
        si = load_study(_DATA, "d.csv", specs_data=b"characteristic,lsl\n1,9\n2,8\n",
                        specs_filename="s.csv")
        assert any("two columns" in w for w in si.warnings)

    def test_nominal_on_a_limit_is_warned(self):
        si = _with_specs("characteristic;lsl;usl;nominal;n\nA;9,9;10,1;10,1;1\n")
        assert any("Row 2" in w and "Nominal sits exactly on the USL" in w for w in si.warnings)


class TestNonFiniteLimits:
    def test_overflowing_derived_limits_are_a_row_error(self):
        si = _with_specs("characteristic;nominal;tol;n\nA;1e308;1e308;1\n")
        assert si.specs[0].error and "finite" in si.specs[0].error
        assert si.specs[0].usl is None


class TestSheetNames:
    @pytest.mark.parametrize("sheet,wanted", [("İstatistik", "istatistik"), ("ISTATISTIK", "ıstatistik"),
                                              ("Ölçüm", "ÖLÇÜM"), ("Specs", "SPECS")])
    def test_turkish_dotted_and_dotless_i(self, sheet, wanted):
        assert study_loader._find_sheet(["Other", sheet], wanted) == sheet

    def test_specs_sheet_named_with_dotted_capital_i(self):
        data = _xlsx({"Veri": [["A"]] + [[float(v)] for v in _VALUES],
                      "Spesifikasyon İstatistik": [["characteristic", "lsl", "usl", "n"], ["A", 9.9, 10.1, 1]]})
        si = load_study(data, "d.xlsx", specs_sheet="spesifikasyon istatistik")
        assert si.ok, si.error


# ---------------------------------------------------------------------------
# Second review, command line and PDF (H1-H8)
# ---------------------------------------------------------------------------
import pypdf  # noqa: E402

from app import cli  # noqa: E402
from app.reporting.study_pdf import StudyMeta, build_study_pdf_bytes  # noqa: E402
from app.services.study import StudyOutcome  # noqa: E402


def _book(path, unit="mm"):
    path.write_bytes(_xlsx({"Data": [["A"]] + [[float(v)] for v in _VALUES],
                            "Specs": [["characteristic", "lsl", "usl", "unit", "n"],
                                      ["A", 9.9, 10.1, unit, 1]]}))
    return path


def _main(capsys, argv):
    code = cli.main([str(a) for a in argv])
    return code, capsys.readouterr().err


class TestCommandLineEdges:
    def test_study_without_results_is_not_a_success(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setattr(cli, "run_study", lambda *a, **k: StudyOutcome(
            ok=False, error="No characteristics were specified, so there is nothing to analyse."))
        code, err = _main(capsys, ["study", _book(tmp_path / "a.xlsx"), "--out", tmp_path / "r.pdf"])
        assert code == cli.EXIT_PARTIAL
        assert "nothing to analyse" in err

    @pytest.mark.parametrize("flag", ["--out", "--summary", "--specs"])
    def test_empty_path_options_are_an_error(self, tmp_path, capsys, flag):
        argv = ["study", _book(tmp_path / "a.xlsx"), flag, ""]
        if flag != "--out":
            argv += ["--out", tmp_path / "r.pdf"]
        code, err = _main(capsys, argv)
        assert code == cli.EXIT_USAGE
        assert flag in err and "empty" in err
        assert not (tmp_path / "a_study.pdf").exists() and not (tmp_path / "r.pdf").exists()

    def test_nul_in_the_report_path_is_a_plain_error(self, tmp_path, capsys):
        code, err = _main(capsys, ["study", _book(tmp_path / "a.xlsx"), "--out", str(tmp_path) + "/a\x00b.pdf"])
        assert code == cli.EXIT_USAGE
        assert "unexpected" not in err and "[U+0000]" in err

    def test_wildcard_in_the_report_path_is_a_plain_error(self, tmp_path, capsys):
        # Windows refuses '*' in a file name; elsewhere it is an ordinary character.
        code, err = _main(capsys, ["study", _book(tmp_path / "a.xlsx"), "--out", tmp_path / "rapor*.pdf"])
        assert "unexpected" not in err
        if os.name == "nt":
            assert code == cli.EXIT_USAGE
        else:
            assert code == cli.EXIT_OK and (tmp_path / "rapor*.pdf").exists()

    def test_surrogate_in_a_summary_cell_is_replaced(self):
        assert cli.csv_cell("m\ud800m") == "m�m"

    def test_summary_bytes_are_made_before_the_report_is_written(self, tmp_path, capsys, monkeypatch):
        def broken(study):
            raise UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")
        monkeypatch.setattr(cli, "_summary_csv", broken)
        code, err = _main(capsys, ["study", _book(tmp_path / "a.xlsx"), "--out", tmp_path / "r.pdf",
                                   "--summary", tmp_path / "s.csv"])
        assert not (tmp_path / "r.pdf").exists()   # nothing half done

    def test_fd_is_closed_when_the_handle_cannot_be_opened(self, tmp_path, monkeypatch):
        import os
        closed = []
        real_close = os.close
        monkeypatch.setattr(cli.os, "fdopen", lambda fd, mode: (_ for _ in ()).throw(OSError(5, "boom")))
        monkeypatch.setattr(cli.os, "close", lambda fd: (closed.append(fd), real_close(fd)))
        with pytest.raises(cli.CliError):
            cli._write_atomic(tmp_path / "x.pdf", lambda h: h.write(b"x"), "report")
        assert len(closed) == 1
        assert list(tmp_path.iterdir()) == []


class TestCoverAndNames:
    def _first_page(self, meta, specs=None):
        frame = pd.DataFrame({"A": _VALUES})
        study = run_study(frame, specs or [CharacteristicSpec("A", lsl=9.9, usl=10.1)])
        pdf = build_study_pdf_bytes(study, meta)
        return pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text()

    @pytest.mark.parametrize("title", ["", "   ", "­"])
    def test_empty_title_falls_back_to_the_default(self, title):
        assert self._first_page(StudyMeta(title=title)).startswith("Process Capability Study")

    def test_empty_cover_fields_are_left_out(self):
        text = self._first_page(StudyMeta(part_id="", customer="  ", prepared_by="Ali"))
        assert "Part ID" not in text and "Customer" not in text and "Prepared by" in text

    def test_name_none_is_unnamed(self):
        frame = pd.DataFrame({"A": _VALUES})
        study = run_study(frame, [CharacteristicSpec(None, lsl=9.9, usl=10.1)])
        assert summary_table(study)[1][0][1] == "(unnamed)"
        assert summary_rows(study)[0]["name"] == ""


class TestAfterReview:
    """Two cases found after the first pass: they were analysed before this wave."""

    @pytest.mark.parametrize("header,value", [("Tolerans (Tolerance)", "0,1"),
                                              ("Tolerance (symmetric)", "0,1"),
                                              ("Nominal (Hedef)", "10"), ("Nominal (target)", "10")])
    def test_alias_words_in_a_bracket_are_not_a_unit(self, header, value):
        si = _with_specs(f"characteristic;lsl;usl;{header};unit;n\nA;9,9;10,1;{value};mm;1\n")
        assert si.specs[0].error is None
        assert (si.specs[0].lsl, si.specs[0].usl) == (9.9, 10.1)

    def test_formula_with_a_stored_empty_text_result_is_a_blank_limit(self):
        import re
        import zipfile
        blob = _xlsx({"Data": _formula_data(), "Specs": _formula_specs('=IF(1=1,"","")')})
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, "w") as dst:
            for info in src.infolist():
                content = src.read(info.filename)
                if info.filename.startswith("xl/worksheets/"):
                    # what Excel saves for a formula whose result is "" (t="str", empty value)
                    content = re.sub(rb'<c r="C2"[^>]*>(<f>[^<]*</f>)(<v>\s*</v>|<v\s*/>)?</c>',
                                     lambda m: b'<c r="C2" t="str">' + m.group(1) + b"<v></v></c>",
                                     content)
                dst.writestr(info, content)
        si = load_study(out.getvalue(), "e.xlsx")
        assert si.specs[0].error is None and si.specs[0].usl is None and si.specs[0].lsl == 9.9


# ---------------------------------------------------------------------------
# F2a: a tolerance header unit when the characteristic has none
# ---------------------------------------------------------------------------
class TestToleranceUnitWithoutUnitColumn:
    def test_tolerance_header_gives_the_unit(self):
        si, r = _tol_study("characteristic;Nominal;Tolerance (mm);n", "Çap;25;0,012;1")
        assert r.status is not StudyStatus.FAILED and r.spec.unit == "mm"
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        taken = [w for w in si.warnings if "unit taken from the tolerance header" in w]
        assert len(taken) == 1 and len(si.warnings) == 1

    def test_same_unit_on_nominal_and_tolerance_headers(self):
        si, r = _tol_study("characteristic;Nominal (mm);Tol (mm);n", "Çap;25;0,012;1")
        assert r.status is not StudyStatus.FAILED and r.spec.unit == "mm"
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        assert len(si.warnings) == 1 and "unit taken from" in si.warnings[0]

    def test_micrometre_tolerance_without_any_other_unit_is_not_analysed(self):
        _, r = _tol_study("characteristic;Nominal;Tolerans (µm);n", "Çap;25;12;1")
        assert r.status is StudyStatus.FAILED and "no unit" in r.outcome.error

    def test_micrometre_tolerance_is_converted_to_the_nominal_header_unit(self):
        si, r = _tol_study("characteristic;Nominal (mm);Tol (µm);n", "Çap;25;12;1")
        assert r.spec.unit == "mm"
        assert (r.spec.lsl, r.spec.usl) == (pytest.approx(24.988), pytest.approx(25.012))
        assert any("converted" in w for w in si.warnings)

    def test_other_unit_from_the_tolerance_header(self):
        si = load_study(("H\n" + "".join(f"{60 + 0.1 * (i % 5)}\n" for i in range(40))).encode(),
                        "d.csv", specs_data="characteristic;Nominal;Tol (HRC);n\nH;60;2;1\n".encode(),
                        specs_filename="s.csv")
        spec = si.specs[0]
        assert spec.error is None and spec.unit == "HRC" and (spec.lsl, spec.usl) == (58, 62)
        assert any("unit taken from the tolerance header" in w for w in si.warnings)

    def test_micrometre_tolerance_with_a_nominal_in_another_unit(self):
        _, r = _tol_study("characteristic;Nominal (in);Tol (µm);n", "Çap;1;12;1")
        assert r.status is StudyStatus.FAILED

    @pytest.mark.parametrize("header", ["Tolerance (0.001 mm)", "Tolerance (10^-3 mm)",
                                        "Tolerance (x10-3)", "Tol (1e-3 mm)"])
    def test_scaled_unit_is_not_taken_as_the_unit(self, header):
        # the review's I1 in another spelling: 12 of 0.001 mm next to a nominal 25
        _, r = _tol_study(f"characteristic;Nominal;{header};n", "Çap;25;12;1")
        assert r.status is StudyStatus.FAILED

    @pytest.mark.parametrize("header", ["Tol (1/min)", "Tol (min-1)", "Tol (mm²)", "Tol (N·m)"])
    def test_exponents_and_per_units_are_taken(self, header):
        si = _with_specs(f"characteristic;nominal;{header};n\nA;10;0,2;1\n")
        assert si.specs[0].error is None and si.specs[0].lsl == pytest.approx(9.8)


# ---------------------------------------------------------------------------
# Closing patch (K1-K3)
# ---------------------------------------------------------------------------
class TestUnitNotesPerColumn:
    """K1: unit notes are one per column and come after the header warnings."""

    def _book(self, rows: int) -> bytes:
        rng = np.random.RandomState(1)
        names = [f"K{i:02d}" for i in range(rows)]
        data = [names] + [[float(v) for v in rng.normal(10, 0.01, rows)] for _ in range(30)]
        specs = [["Characteristic", "Nominal", "Tolerance (mm)", "LSL", "Üst Spec", "n"]]
        specs += [[nm, 10, 0.05, None, None, 1] for nm in names[:-1]]
        specs.append([names[-1], None, None, 9.95, 10.05, 1])
        return _xlsx({"Data": data, "Specs": specs})

    def test_one_note_for_the_column_and_the_header_warning_first(self):
        si = load_study(self._book(40), "f.xlsx")
        taken = [w for w in si.warnings if "unit taken from" in w]
        assert taken == ["Rows 2-40: unit taken from the tolerance header: 'mm' (column "
                         "'Tolerance (mm)') for 39 rows, as the characteristic has no unit of its own."]
        assert "Üst Spec" in si.warnings[0]
        assert si.warnings.index(taken[0]) > 0

    def test_console_shows_the_unrecognised_header(self, tmp_path, capsys):
        book = tmp_path / "f.xlsx"
        book.write_bytes(self._book(40))
        cli.main(["study", str(book), "--out", str(tmp_path / "r.pdf"), "--quiet"])
        assert "Üst Spec" in capsys.readouterr().err

    def test_report_keeps_the_header_warning_with_500_rows(self):
        from app.reporting.study_pdf import listed_warnings
        si = load_study(self._book(500), "f.xlsx")
        shown, hidden = listed_warnings(si.warnings)
        assert hidden == 0 and any("Üst Spec" in w for w in shown)
        assert len([w for w in si.warnings if "unit taken from" in w]) == 1

    def test_conversion_note_per_column_with_an_example(self):
        si, _ = _tol_study("characteristic;nominal;Tolerans (µm);Birim;n", "Çap;25;12;mm;1")
        (note,) = [w for w in si.warnings if "converted" in w]
        assert note.startswith("Row 2:") and "12 µm is 0.012 mm" in note

    def test_row_ranges(self):
        from app.services.study_loader import _row_ranges
        assert _row_ranges([2, 3, 4, 7, 9, 10]) == "2-4, 7, 9-10"
        assert _row_ranges([5]) == "5"


class TestUnitRowLabelAndCount:
    """K2: a 'Birim' label cell is skipped; 'adet' and 'pcs' are units."""

    def _study(self, second_row: list):
        data = _shifted_subgroups()
        rows = [["Parça No", "Çap"], second_row] + [[i + 1, float(v)] for i, v in enumerate(data)]
        specs = [["characteristic", "lsl", "usl", "subgroup_size"], ["Çap", 9.9, 10.1, 5]]
        si = load_study(_xlsx({"Data": rows, "Specs": specs}), "u.xlsx")
        return si, run_study(si.frame, si.specs).results[0]

    @pytest.mark.parametrize("label", ["Birim", "BİRİM", "unit", "Units"])
    def test_label_cell_is_skipped(self, label):
        si, r = self._study([label, "mm"])
        assert len(si.frame) == _K * _N and si.specs[0].unit == "mm"
        assert r.outcome.capability.capability.cp == pytest.approx(
            _cp_of_true_subgroups(_shifted_subgroups()), rel=1e-9)
        assert any("unit row" in w for w in si.warnings)

    @pytest.mark.parametrize("count", ["adet", "ad", "pcs", "pc"])
    def test_count_units(self, count):
        si, r = self._study([count, "mm"])
        assert len(si.frame) == _K * _N
        assert r.outcome.capability.capability.cp == pytest.approx(
            _cp_of_true_subgroups(_shifted_subgroups()), rel=1e-9)

    def test_only_a_label_is_not_a_unit_row(self):
        si, _ = self._study(["Birim", None])
        assert len(si.frame) == _K * _N + 1
        assert any("shifted" in w for w in si.warnings)


class TestRowNumberColumnN:
    """K3: a bare N/n column numbering the rows 1..k is not the subgroup size."""

    def _specs(self, header: str, sizes, extra: str = ""):
        rows = "".join(f"{s};{c};9,9;10,1{extra and ';5'}\n" for s, c in zip(sizes, "ABCD"))
        return _with_specs(f"{header};characteristic;lsl;usl{extra}\n" + rows)

    @pytest.mark.parametrize("header", ["N", "n", " n "])
    def test_row_numbers_are_not_subgroup_sizes(self, header):
        si = self._specs(header, [1, 2, 3, 4])
        assert [s.subgroup_size for s in si.specs] == [None] * 4
        assert any("looks like a row number" in w for w in si.warnings)

    def test_real_subgroup_sizes_under_n_are_kept(self):
        si = self._specs("n", [5, 5, 5, 5])
        assert [s.subgroup_size for s in si.specs] == [5] * 4
        assert not any("row number" in w for w in si.warnings)

    def test_two_rows_are_not_enough_to_tell(self):
        si = _with_specs("n;characteristic;lsl;usl\n1;A;9,9;10,1\n2;B;9,9;10,1\n")
        assert [s.subgroup_size for s in si.specs] == [1, 2]

    def test_subgroup_size_column_after_a_row_number_column_is_used(self):
        si = self._specs("N", [1, 2, 3, 4], extra=";Subgroup Size")
        assert [s.subgroup_size for s in si.specs] == [5] * 4
        assert not any("repeats" in w for w in si.warnings)

    def test_explicit_subgroup_size_header_is_not_checked(self):
        si = self._specs("Subgroup Size", [1, 2, 3, 4])
        assert [s.subgroup_size for s in si.specs] == [1, 2, 3, 4]


# ---------------------------------------------------------------------------
# Exclusion notes cite the rows of the sheet, not 0-based data positions
# ---------------------------------------------------------------------------
class TestExclusionNotesUseSheetRows:
    """Sheet row 1 is the header; the notes name the row the customer sees in Excel."""

    @staticmethod
    def _book(*, unit_row: bool, blank_at: int, text_at: int) -> bytes:
        rows: list[list] = [["Çap"]] + ([["mm"]] if unit_row else [])
        for i in range(20):
            if i == blank_at:
                rows.append([None])
            elif i == text_at:
                rows.append(["n/a"])
            else:
                rows.append([10.0 + 0.001 * (i % 5)])
        specs = [["characteristic", "lsl", "usl", "subgroup_size"], ["Çap", 9.9, 10.1, 1]]
        return _xlsx({"Data": rows, "Specs": specs})

    def _notes(self, raw: bytes) -> tuple[str, ...]:
        study_input = load_study(raw, "rows.xlsx")
        study = run_study(study_input.frame, study_input.specs)
        return study.results[0].bundle.methodology.exclusion_notes

    def test_plain_sheet(self):
        # data position 3 is sheet row 5 (header row 1, first reading row 2)
        notes = self._notes(self._book(unit_row=False, blank_at=3, text_at=7))
        assert notes[0].startswith("Row 5: ") and notes[1].startswith("Row 9: ")

    def test_unit_row_shifts_by_one_more(self):
        # a unit row under the header takes sheet row 2; readings start at row 3
        notes = self._notes(self._book(unit_row=True, blank_at=3, text_at=7))
        assert notes[0].startswith("Row 6: ") and notes[1].startswith("Row 10: ")

    def test_incomplete_subgroup_block_cites_sheet_rows(self):
        rows: list[list] = [["Çap"]] + [[10.0 + 0.001 * (i % 5)] for i in range(30)]
        rows[1 + 6] = [None]  # data position 6: the second subgroup of five has a gap
        specs = [["characteristic", "lsl", "usl", "subgroup_size"], ["Çap", 9.9, 10.1, 5]]
        notes = self._notes(_xlsx({"Data": rows, "Specs": specs}))
        blocks = [n for n in notes if "subgroup excluded" in n]
        assert blocks and blocks[0].startswith("Rows 7-11: "), notes
