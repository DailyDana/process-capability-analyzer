"""Study loader (``app.services.study_loader``): customer files into a ``StudyInput``.

All fixtures are built in memory (text, or ``openpyxl`` for workbooks); no
binary file is added to the repository.
"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook

from app.services import study_loader
from app.services.analysis import ChartKind
from app.services.study import CharacteristicSpec, StudyOptions, StudyStatus, run_study
from app.services.study_loader import StudyInput, load_study, parse_specs, read_table


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    """A workbook from {sheet name: rows}; the first sheet is created first."""
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _readings(seed: int, mean: float, sd: float, n: int) -> list[float]:
    return [round(float(v), 4) for v in np.random.RandomState(seed).normal(mean, sd, n)]


def _data_rows(n: int = 20) -> list[list]:
    a = _readings(1, 10.0, 0.1, n)
    b = _readings(2, 50.0, 0.5, n)
    return [["Diameter", "Length"]] + [[x, y] for x, y in zip(a, b)]


SPEC_ROWS = [
    ["characteristic", "lsl", "usl", "nominal", "unit", "subgroup_size", "chart"],
    ["Diameter", 9.5, 10.5, 10.0, "mm", 5, "xbar_r"],
    ["Length", 48, 52, None, "mm", 1, "imr"],
]


def _csv(text: str, encoding: str = "utf-8") -> bytes:
    return text.encode(encoding)


def _without_unit_notes(study: StudyInput) -> StudyInput:
    """The study without the decision F2a notes ("unit taken from the ... header").

    The end-to-end header tests use tables without a unit column whose tolerance
    headers carry a unit; since F2a that unit becomes the characteristic's unit
    with a note. These tests are about how the header is read, so the note is set
    aside and everything else is checked as before.
    """
    import dataclasses
    kept = tuple(w for w in study.warnings if "unit taken from the" not in w)
    return dataclasses.replace(study, warnings=kept)


# ---------------------------------------------------------------------------
# Excel workbooks
# ---------------------------------------------------------------------------
class TestExcel:
    def test_two_sheet_workbook(self):
        data = _xlsx({"Data": _data_rows(), "Specs": SPEC_ROWS})
        study = load_study(data, "study.xlsx")
        assert study.ok, study.error
        assert study.source_name == "study.xlsx"
        assert list(study.frame.columns) == ["Diameter", "Length"]
        assert len(study.frame) == 20
        assert [s.name for s in study.specs] == ["Diameter", "Length"]
        first = study.specs[0]
        assert (first.lsl, first.usl, first.nominal, first.unit) == (9.5, 10.5, 10.0, "mm")
        assert first.subgroup_size == 5 and first.chart is ChartKind.XBAR_R
        assert study.specs[1].chart is ChartKind.IMR and study.specs[1].nominal is None
        assert study.warnings == ()

    def test_specs_sheet_may_come_first_and_name_ignores_case(self):
        data = _xlsx({"SPECS": SPEC_ROWS, "Veri": _data_rows()})
        study = load_study(data, "study.xlsx")
        assert study.ok, study.error
        assert list(study.frame.columns) == ["Diameter", "Length"]
        assert len(study.specs) == 2

    def test_named_data_sheet(self):
        data = _xlsx({"Old": [["x"], [1]], "New": _data_rows(), "Specs": SPEC_ROWS})
        study = load_study(data, "study.xlsm", sheet="new")
        assert study.ok, study.error
        assert list(study.frame.columns) == ["Diameter", "Length"]
        missing = load_study(data, "study.xlsx", sheet="Nope")
        assert not missing.ok
        assert "'Nope'" in missing.error and "'Old'" in missing.error and "'New'" in missing.error

    def test_data_only_workbook_with_separate_spec_csv(self):
        data = _xlsx({"Data": _data_rows()})
        specs = _csv("characteristic,lsl,usl\nDiameter,9.5,10.5\n")
        study = load_study(data, "study.xlsx", specs_data=specs, specs_filename="specs.csv")
        assert study.ok, study.error
        assert [s.name for s in study.specs] == ["Diameter"]
        assert study.specs[0].usl == 10.5

    def test_data_only_workbook_with_separate_spec_workbook(self):
        data = _xlsx({"Data": _data_rows()})
        specs = _xlsx({"Other": [["x"], [1]], "specs": SPEC_ROWS})
        study = load_study(data, "d.xlsx", specs_data=specs, specs_filename="s.xlsx")
        assert study.ok, study.error
        assert len(study.specs) == 2

    def test_missing_specs_sheet_lists_the_sheets(self):
        data = _xlsx({"Data": _data_rows(), "Notes": [["a"], [1]]})
        study = load_study(data, "study.xlsx")
        assert not study.ok and study.frame is None
        assert "'Specs'" in study.error and "'Data'" in study.error and "'Notes'" in study.error

    def test_only_a_specs_sheet_has_no_data_sheet(self):
        study = load_study(_xlsx({"Specs": SPEC_ROWS}), "study.xlsx")
        assert not study.ok and "no data sheet" in study.error

    def test_text_numbers_with_decimal_comma(self):
        rows = [["Diameter"]] + [[f"{v:.1f}".replace(".", ",")] for v in (10.0, 10.1, 9.9, 10.2)]
        rows.append(["abc"])
        data = _xlsx({"Data": rows, "Specs": SPEC_ROWS[:2]})
        study = load_study(data, "study.xlsx")
        assert study.ok, study.error
        column = study.frame["Diameter"].tolist()
        assert column[:4] == [10.0, 10.1, 9.9, 10.2]
        assert column[4] == "abc"          # not a number: kept for the cleaning layer

    def test_text_limit_with_decimal_comma_in_specs_sheet(self):
        specs = [["characteristic", "lsl", "usl"], ["Diameter", "9,5", "10,5"]]
        study = load_study(_xlsx({"Data": _data_rows(), "Specs": specs}), "study.xlsx")
        assert study.ok, study.error
        assert (study.specs[0].lsl, study.specs[0].usl) == (9.5, 10.5)

    def test_numeric_header_and_name_match(self):
        data = _xlsx({"Data": [[1, 2], [5.0, 6.0], [5.1, 6.1]], "Specs": [
            ["characteristic", "usl"], [1.0, 9], ["2", 9]]})
        study = load_study(data, "study.xlsx")
        assert study.ok, study.error
        assert list(study.frame.columns) == ["1", "2"]
        assert [s.name for s in study.specs] == ["1", "2"]

    def test_formulas_are_never_evaluated(self):
        # A formula cell is read as the value Excel stored (none, in a file written
        # by a library); a text cell that merely looks like a formula stays text.
        book = Workbook()
        sheet = book.active
        sheet.title = "Data"
        sheet.append(["Diameter"])
        sheet.append(["=1+1"])                       # a real formula
        sheet.append(["@SUM(A1)"])
        sheet.append(["placeholder"])
        sheet["A4"].value = "=2+2"
        sheet["A4"].data_type = "s"                  # explicit text
        sheet.append([10.0])
        specs = book.create_sheet("Specs")
        for row in SPEC_ROWS[:2]:
            specs.append(row)
        buffer = io.BytesIO()
        book.save(buffer)
        study = load_study(buffer.getvalue(), "study.xlsx")
        assert study.ok, study.error
        column = study.frame["Diameter"].tolist()
        assert pd.isna(column[0])                    # not computed to 2
        assert column[1:3] == ["@SUM(A1)", "=2+2"]

    def test_corrupt_and_wrong_files_give_plain_errors(self):
        for name, blob in [
            ("broken.xlsx", b"this is not a zip file"),
            ("empty.xlsx", b""),
            ("old.xls", b"\xd0\xcf\x11\xe0 old format"),
        ]:
            study = load_study(blob, name)
            assert not study.ok and study.error, name
        assert "old Excel file" in load_study(b"x", "old.xls").error

    def test_zip_without_workbook_parts(self):
        buffer = io.BytesIO()
        import zipfile

        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("hello.txt", "hi")
        study = load_study(buffer.getvalue(), "fake.xlsx")
        assert not study.ok and study.error

    def test_oversized_input_is_refused(self, monkeypatch):
        monkeypatch.setattr(study_loader, "MAX_FILE_BYTES", 100)
        study = load_study(b"x" * 101, "big.csv", specs_data=b"characteristic\nA\n", specs_filename="s.csv")
        assert not study.ok and "too large" in study.error
        monkeypatch.setattr(study_loader, "MAX_UNZIPPED_BYTES", 10)
        study = load_study(_xlsx({"Data": _data_rows(), "Specs": SPEC_ROWS}), "z.xlsx")
        assert not study.ok and "too large" in study.error

    def test_size_message_never_says_0_mb(self, monkeypatch):
        # Below 1 MB the size is in KB with one decimal (a small limit used to read "0 MB").
        monkeypatch.setattr(study_loader, "MAX_FILE_BYTES", 10_000)
        study = load_study(b"x" * 12_019, "big.csv", specs_data=b"characteristic\nA\n",
                           specs_filename="s.csv")
        assert not study.ok and "0 MB" not in study.error
        assert "(11.7 KB); the limit is 9.8 KB" in study.error
        monkeypatch.setattr(study_loader, "MAX_FILE_BYTES", 50 * 1024 * 1024)
        assert study_loader._size_text(int(50.5 * 1024 * 1024)) == "50.5 MB"

    def test_read_table_first_sheet_and_named_sheet(self):
        blob = _xlsx({"A": [["x"], [1], [2]], "B": [["y"], [3]]})
        assert list(read_table(blob, "f.xlsx").columns) == ["x"]
        assert read_table(blob, "f.xlsx", sheet="b")["y"].tolist() == [3.0]
        with pytest.raises(ValueError, match="'C'"):
            read_table(blob, "f.xlsx", sheet="C")


# ---------------------------------------------------------------------------
# Text files
# ---------------------------------------------------------------------------
class TestText:
    def test_semicolon_csv_with_decimal_comma(self):
        text = "Diameter;Length\n10,1;50,2\n9,9;49,8\n10,0;50,0\n"
        frame = read_table(_csv(text), "d.csv")
        assert frame["Diameter"].tolist() == [10.1, 9.9, 10.0]
        assert frame["Length"].tolist() == [50.2, 49.8, 50.0]
        assert frame["Diameter"].dtype == "float64"

    def test_comma_csv_with_decimal_point(self):
        frame = read_table(_csv("a,b\n1.5,2\n2.5,3\n"), "d.csv")
        assert frame["a"].tolist() == [1.5, 2.5] and frame["b"].tolist() == [2.0, 3.0]

    def test_quoted_decimal_comma_in_a_comma_csv_stays_text(self):
        # With "," as the separator a quoted "1,5" is not converted (review round 1, decision 1).
        frame = read_table(_csv('a,b\n"1,5",2\n"2,5",3\n'), "d.csv")
        assert frame["a"].tolist() == ["1,5", "2,5"]
        assert frame["b"].tolist() == [2.0, 3.0]

    def test_tab_separated(self):
        for name in ("d.tsv", "d.txt", "d.csv"):
            frame = read_table(_csv("a\tb\n1,5\t2\n2,5\t3\n"), name)
            assert list(frame.columns) == ["a", "b"], name
            assert frame["a"].tolist() == [1.5, 2.5], name

    def test_single_column_with_decimal_commas_is_not_split(self):
        frame = read_table(_csv("Diameter\n12,5\n13,1\n12,9\n"), "d.csv")
        assert list(frame.columns) == ["Diameter"]
        assert frame["Diameter"].tolist() == [12.5, 13.1, 12.9]

    def test_semicolon_wins_over_commas_in_names(self):
        frame = read_table(_csv("Çap, mm;Boy, mm\n1,5;2,5\n3,5;4,5\n"), "d.csv")
        assert list(frame.columns) == ["Çap, mm", "Boy, mm"]
        assert frame["Boy, mm"].tolist() == [2.5, 4.5]

    def test_cp1254_encoding(self):
        text = "Çap;Şekil\n10,5;1\n10,6;2\n"
        frame = read_table(_csv(text, "cp1254"), "d.csv")
        assert list(frame.columns) == ["Çap", "Şekil"]
        assert frame["Çap"].tolist() == [10.5, 10.6]

    def test_utf8_bom_and_utf16(self):
        text = "Çap;x\n1,5;2\n"
        assert list(read_table(text.encode("utf-8-sig"), "d.csv").columns) == ["Çap", "x"]
        assert list(read_table(text.encode("utf-16"), "d.txt").columns) == ["Çap", "x"]

    def test_blank_lines_and_blank_cells(self):
        text = "a;b\n\n1;2\n\n;3\n4;\n;;\n\n"
        frame = read_table(_csv(text), "d.csv")
        # trailing blank rows are trimmed; the empty lines between data stay as blank rows
        assert len(frame) == 5
        a, b = frame["a"].tolist(), frame["b"].tolist()
        assert [bool(np.isnan(v)) for v in a] == [True, False, True, True, False]
        assert [v for v in a if not np.isnan(v)] == [1.0, 4.0]
        assert [bool(np.isnan(v)) for v in b] == [True, False, True, False, True]
        assert [v for v in b if not np.isnan(v)] == [2.0, 3.0]

    def test_column_names_are_stripped(self):
        frame = read_table(_csv("  Diameter ; Length\n1;2\n"), "d.csv")
        assert list(frame.columns) == ["Diameter", "Length"]

    def test_more_values_than_header_is_an_error(self):
        with pytest.raises(ValueError, match="Line 3.*3 values.*header has 2"):
            read_table(_csv("a;b\n1;2\n1;2;3\n"), "d.csv")

    def test_empty_trailing_separator_is_tolerated(self):
        frame = read_table(_csv("a;b\n1;2;\n3;4;\n"), "d.csv")
        assert list(frame.columns) == ["a", "b"] and len(frame) == 2

    def test_short_rows_are_padded_not_shifted(self):
        frame = read_table(_csv("a;b\n1;2\n3\n"), "d.csv")
        assert frame["a"].tolist() == [1.0, 3.0]
        assert np.isnan(frame["b"].tolist()[1])

    def test_header_only_and_empty_files(self):
        with pytest.raises(ValueError, match="no data rows"):
            read_table(_csv("a;b\n"), "d.csv")
        with pytest.raises(ValueError, match="empty"):
            read_table(b"", "d.csv")
        with pytest.raises(ValueError, match="no columns"):
            read_table(_csv("\n\n;;\n"), "d.csv")

    def test_binary_and_undecodable_text(self):
        with pytest.raises(ValueError, match="binary"):
            read_table(b"a\x00b\x00\n1\x002\x00\n", "d.csv")
        with pytest.raises(ValueError, match="decoded"):
            read_table(b"a;b\n\x81;\x8d\n", "d.csv")

    def test_unsupported_type_and_hostile_file_name(self):
        name = "<b>x</b> ' \"; ../../etc/passwd =cmd().pdf"
        with pytest.raises(ValueError) as caught:
            read_table(b"abc", name)
        assert name in str(caught.value)             # echoed as plain text, unchanged
        study = load_study(b"abc", name)
        assert not study.ok and name in study.error and study.source_name == name

    def test_huge_field_is_an_error_not_a_crash(self):
        study = load_study(
            _csv("a\n" + "9" * 200_000 + "\n"), "d.csv",
            specs_data=_csv("characteristic\na\n"), specs_filename="s.csv",
        )
        assert not study.ok and study.error

    def test_cells_are_not_evaluated(self):
        frame = read_table(_csv('a\n=1+1\n"@SUM(A1)"\n__import__("os")\n'), "d.csv")
        assert frame["a"].tolist() == ["=1+1", "@SUM(A1)", '__import__("os")']


# ---------------------------------------------------------------------------
# Specification table
# ---------------------------------------------------------------------------
def _spec_frame(text: str) -> pd.DataFrame:
    return read_table(_csv(text), "specs.csv")


class TestParseSpecs:
    def test_turkish_headers(self):
        specs, errors, warnings = parse_specs(_spec_frame(
            "Karakteristik;ASL;ÜSL;Nominal;Birim;Alt grup\nÇap;9,5;10,5;10;mm;5\n"
        ))
        assert errors == [] and warnings == []
        assert specs == (CharacteristicSpec(
            name="Çap", lsl=9.5, usl=10.5, nominal=10.0, unit="mm", subgroup_size=5),)

    def test_dotted_and_dotless_i(self):
        specs, errors, warnings = parse_specs(_spec_frame(
            "KARAKTERİSTİK;BİRİM;Alt Grup Büyüklüğü;ÜST LİMİT;ALT LİMİT\nÇap;mm;4;10,5;9,5\n"
        ))
        assert errors == [] and warnings == []
        (spec,) = specs
        assert (spec.unit, spec.subgroup_size, spec.usl, spec.lsl) == ("mm", 4, 10.5, 9.5)
        specs, errors, warnings = parse_specs(_spec_frame(
            "karakterIstik;Birim;altgrupbuyuklugu;target\nX;mm;3;5\n"
        ))
        assert errors == [] and warnings == []
        assert (specs[0].unit, specs[0].subgroup_size, specs[0].nominal) == ("mm", 3, 5.0)

    def test_every_documented_alias(self):
        aliases = {
            "characteristic": "characteristic karakteristik ozellik özellik name ad olcu ölçü",
            "lsl": "lsl asl altlimit altspesifikasyonlimiti min",
            "usl": "usl üsl ustlimit üstlimit ustspesifikasyonlimiti üstspesifikasyonlimiti max",
            "nominal": "nominal hedef target",
            "unit": "unit birim",
            "subgroup_size": "subgroupsize n altgrup altgrupbuyuklugu altgrupbüyüklüğü",
            "chart": "chart kart grafik",
        }
        for key, names in aliases.items():
            for alias in names.split():
                assert study_loader._map_header(alias) == key, alias
                assert study_loader._map_header(f"  {alias.upper()} ") == key, alias
        assert study_loader._map_header("Sub-group Size") == "subgroup_size"

    def test_chart_values(self):
        names = {
            "xbar_r": ChartKind.XBAR_R, "XBAR-R": ChartKind.XBAR_R, "x-bar/r": ChartKind.XBAR_R,
            "XR": ChartKind.XBAR_R, "X̄–R": ChartKind.XBAR_R,
            "xbar_s": ChartKind.XBAR_S, "xbar-s": ChartKind.XBAR_S, "X-Bar/S": ChartKind.XBAR_S,
            "xs": ChartKind.XBAR_S,
            "imr": ChartKind.IMR, "I-MR": ChartKind.IMR, "İMR": ChartKind.IMR,
            "I–MR": ChartKind.IMR,
            "": None, "auto": None, "AUTO": None,
        }
        text = "characteristic;chart\n" + "".join(f"c{i};{v}\n" for i, v in enumerate(names))
        specs, errors, _ = parse_specs(_spec_frame(text))
        assert errors == []
        assert [s.chart for s in specs] == list(names.values())

    def test_unknown_chart_is_a_row_error(self):
        specs, errors, _ = parse_specs(_spec_frame(
            "characteristic;usl;chart\nA;5;pareto\nB;5;imr\n"))
        assert len(specs) == 2
        assert specs[0].error and "Row 2:" in specs[0].error and "'pareto'" in specs[0].error
        assert specs[1].error is None and specs[1].chart is ChartKind.IMR
        assert errors == [specs[0].error]

    def test_non_numeric_limit(self):
        specs, errors, _ = parse_specs(_spec_frame(
            "characteristic;lsl;usl\nA;9;10\nB;abc;10\nC;9;1,2,3\n"))
        assert specs[0].error is None
        assert specs[1].error == "Row 3: lsl 'abc' is not a number."
        assert specs[2].error == "Row 4: usl '1,2,3' is not a number."
        assert errors == [specs[1].error, specs[2].error]
        assert [s.name for s in specs] == ["A", "B", "C"]      # the bad rows are kept, not dropped

    def test_several_problems_in_one_row_share_the_prefix(self):
        (spec,), errors, _ = parse_specs(_spec_frame(
            "characteristic;lsl;usl;n\nA;x;y;0\n"))
        assert spec.error.startswith("Row 2: ") and spec.error.count("Row 2:") == 1
        assert "lsl 'x'" in spec.error and "usl 'y'" in spec.error and "subgroup_size '0'" in spec.error

    def test_subgroup_size_must_be_a_whole_number(self):
        text = "characteristic;n\nA;5\nB;5.0\nC;2,5\nD;-1\nE;abc\nF;0\nG;\n"
        specs, errors, _ = parse_specs(_spec_frame(text))
        assert [s.subgroup_size for s in specs] == [5, 5, None, None, None, None, None]
        assert [bool(s.error) for s in specs] == [False, False, True, True, True, True, False]

    def test_limit_values_are_floats_and_blank_is_none(self):
        specs, _, _ = parse_specs(_spec_frame("characteristic;lsl;usl;nominal\nA;9;;\nB; ;11;10,5\n"))
        assert (specs[0].lsl, specs[0].usl, specs[0].nominal) == (9.0, None, None)
        assert (specs[1].lsl, specs[1].usl, specs[1].nominal) == (None, 11.0, 10.5)
        assert all(isinstance(v, float) for v in (specs[1].usl, specs[1].nominal))

    def test_blank_name_rows_are_skipped(self):
        frame = pd.DataFrame({
            "characteristic": ["A", None, "  ", float("nan"), "B"],
            "usl": [1, 2, None, None, 3],
        })
        specs, errors, warnings = parse_specs(frame)
        assert [s.name for s in specs] == ["A", "B"] and errors == []
        assert warnings == [
            "Row 3: has no characteristic name and was skipped.",
        ]

    def test_missing_characteristic_column_names_the_headers_found(self):
        specs, errors, _ = parse_specs(pd.DataFrame({"Foo": ["A"], "usl": [1]}))
        assert specs == () and len(errors) == 1
        assert "'characteristic'" in errors[0] and "'Foo'" in errors[0] and "'usl'" in errors[0]

    def test_unknown_and_repeated_headers_are_warnings(self):
        specs, errors, warnings = parse_specs(_spec_frame(
            "characteristic;usl;Comment;max\nA;5;hi;6\n"))
        assert errors == [] and specs[0].usl == 5.0
        assert "Column 'Comment' in the specification table was not recognised and was ignored." in warnings
        assert any("'max'" in w and "repeats 'usl'" in w for w in warnings)

    def test_tolerance_columns(self):
        text = (
            "characteristic;nominal;usl;lsl;tol_plus;tol_minus;tol\n"
            "A;10;;;0,2;0,1;\n"          # asymmetric
            "B;10;;;;;0,5\n"             # symmetric
            "C;10;11;;0,2;0,1;\n"        # explicit USL wins, LSL derived
            "D;10;;;0,2;;\n"             # plus side only
            "E;;;;0,2;0,1;\n"            # no nominal: nothing to derive from
        )
        specs, errors, _ = parse_specs(_spec_frame(text))
        assert errors == []
        got = [(s.lsl, s.usl) for s in specs]
        assert got[0] == pytest.approx((9.9, 10.2))
        assert got[1] == pytest.approx((9.5, 10.5))
        assert got[2] == pytest.approx((9.9, 11.0))
        assert got[3] == (None, pytest.approx(10.2))
        assert got[4] == (None, None)

    def test_tolerance_header_variants_and_sign(self):
        specs, errors, warnings = parse_specs(_spec_frame(
            "Karakteristik;Hedef;Tolerans ±\nA;10;-0,5\n"))
        assert errors == [] and warnings == []
        assert (specs[0].lsl, specs[0].usl) == pytest.approx((9.5, 10.5))
        specs, _, _ = parse_specs(_spec_frame(
            "Karakteristik;Nominal;Üst Tolerans;Alt Tolerans\nA;10;0,3;-0,2\n"))
        assert (specs[0].lsl, specs[0].usl) == pytest.approx((9.8, 10.3))

    def test_bad_tolerance_is_a_row_error(self):
        (spec,), errors, _ = parse_specs(_spec_frame("characteristic;nominal;tol\nA;10;wide\n"))
        assert spec.error == "Row 2: tol 'wide' is not a number." and errors == [spec.error]

    def test_unit_is_text(self):
        specs, _, _ = parse_specs(pd.DataFrame({"characteristic": ["A", "B"], "unit": [5, None]}))
        assert specs[0].unit == "5" and specs[1].unit is None

    def test_does_not_fix_chart_and_size_combinations(self):
        specs, errors, _ = parse_specs(_spec_frame(
            "characteristic;chart;n\nA;imr;5\nB;xbar_r;1\n"))
        assert errors == []
        assert (specs[0].chart, specs[0].subgroup_size) == (ChartKind.IMR, 5)
        assert (specs[1].chart, specs[1].subgroup_size) == (ChartKind.XBAR_R, 1)

    def test_duplicate_names_are_kept(self):
        specs, errors, warnings = parse_specs(_spec_frame("characteristic;usl\nA;1\nA;2\n"))
        assert [s.name for s in specs] == ["A", "A"] and errors == [] and warnings == []

    def test_non_numeric_cells_in_numeric_columns_of_a_dataframe(self):
        frame = pd.DataFrame({"characteristic": ["A"], "usl": [float("inf")], "lsl": [True]})
        (spec,), errors, _ = parse_specs(frame)
        assert spec.error and "usl 'inf'" in spec.error and "lsl 'True'" in spec.error


# ---------------------------------------------------------------------------
# load_study: whole-study behaviour
# ---------------------------------------------------------------------------
class TestLoadStudy:
    def test_csv_data_needs_specs(self):
        study = load_study(_csv("a;b\n1;2\n"), "d.csv")
        assert not study.ok and "separate" in study.error

    def test_csv_data_with_turkish_spec_csv(self):
        data = _csv("Çap;Boy\n10,1;50,2\n9,9;49,8\n10,0;50,0\n10,2;50,1\n9,8;49,9\n")
        specs = _csv("Karakteristik;ASL;ÜSL;Nominal;Birim;Alt grup\nÇap;9,5;10,5;10;mm;5\n", "cp1254")
        study = load_study(data, "d.csv", specs_data=specs, specs_filename="spec.csv")
        assert study.ok, study.error
        assert study.specs[0].name == "Çap" and study.specs[0].subgroup_size == 5
        assert study.frame["Çap"].tolist()[0] == 10.1

    def test_spec_file_without_a_known_extension_is_sniffed(self):
        data = _xlsx({"Data": _data_rows()})
        as_xlsx = load_study(data, "d.xlsx", specs_data=_xlsx({"Specs": SPEC_ROWS}))
        as_csv = load_study(data, "d.xlsx", specs_data=_csv("characteristic,usl\nDiameter,10.5\n"))
        assert as_xlsx.ok and as_csv.ok, (as_xlsx.error, as_csv.error)
        assert len(as_xlsx.specs) == 2 and len(as_csv.specs) == 1

    def test_specification_table_without_characteristic_column(self):
        data = _xlsx({"Data": _data_rows(), "Specs": [["Foo", "usl"], ["A", 1]]})
        study = load_study(data, "d.xlsx")
        assert not study.ok and "'characteristic'" in study.error and "'Foo'" in study.error

    def test_specification_table_without_rows(self):
        header_only = _xlsx({"Data": _data_rows(), "Specs": [["characteristic", "usl"]]})
        assert not load_study(header_only, "d.xlsx").ok
        nameless = _xlsx({"Data": _data_rows(), "Specs": [["characteristic", "usl"], [None, 3]]})
        study = load_study(nameless, "d.xlsx")
        assert not study.ok and "no characteristic rows" in study.error
        blank_sheet = _xlsx({"Data": _data_rows(), "Specs": [[None]]})
        assert not load_study(blank_sheet, "d.xlsx").ok

    def test_bad_row_does_not_stop_the_study(self):
        specs = [
            ["characteristic", "lsl", "usl", "chart"],
            ["Diameter", 9.5, 10.5, "pareto"],
            ["Length", "abc", 52, None],
            [None, 1, 2, None],
            ["Length", 48, 52, None],
        ]
        study = load_study(_xlsx({"Data": _data_rows(), "Specs": specs}), "d.xlsx")
        assert study.ok, study.error
        assert [s.name for s in study.specs] == ["Diameter", "Length", "Length"]
        assert [bool(s.error) for s in study.specs] == [True, True, False]
        assert any(w.startswith("Row 2: chart 'pareto'") for w in study.warnings)
        assert "Row 3: lsl 'abc' is not a number." in study.warnings
        assert not any("Duplicate" in w for w in study.warnings)   # run_study reports that

    def test_unreadable_specification_file(self):
        data = _xlsx({"Data": _data_rows()})
        study = load_study(data, "d.xlsx", specs_data=b"PK\x03\x04junk", specs_filename="s.xlsx")
        assert not study.ok and "s.xlsx" in study.error
        study = load_study(data, "d.xlsx", specs_data=b"", specs_filename="s.csv")
        assert not study.ok and "empty" in study.error

    def test_load_study_never_raises(self, monkeypatch):
        def boom(*_a, **_k):
            raise RuntimeError("surprise")

        monkeypatch.setattr(study_loader, "_frame_from_grid", boom)
        study = load_study(_xlsx({"Data": _data_rows(), "Specs": SPEC_ROWS}), "d.xlsx")
        assert not study.ok and "surprise" in study.error

    def test_study_input_is_frozen(self):
        study = load_study(b"x", "x.pdf")
        assert isinstance(study, StudyInput)
        with pytest.raises(Exception):
            study.ok = True  # type: ignore[misc]


# ---------------------------------------------------------------------------
# End to end: load_study -> run_study
# ---------------------------------------------------------------------------
class TestEndToEnd:
    def test_workbook_to_study_outcome(self):
        n = 50
        stable = _readings(11, 10.0, 0.04, n)        # Cpk well above 1.33 with 9.5..10.5
        wide = _readings(12, 10.0, 0.30, n)          # Cpk below 1
        singles = _readings(13, 50.0, 0.2, n)
        rows = [["Stable", "Wide", "Singles", "Extra", "Short"]]
        for i in range(n):
            rows.append([stable[i], wide[i], singles[i], 1.0, singles[i] if i < 30 else None])
        specs = [
            ["characteristic", "lsl", "usl", "unit", "subgroup_size", "chart"],
            ["Stable", 9.5, 10.5, "mm", 5, None],
            ["Wide", 9.5, 10.5, "mm", 5, "xbar_r"],
            ["Singles", 48, 52, "mm", 1, "imr"],
            ["Short", 48, 52, "mm", 1, "imr"],
            ["Ghost", 1, 2, None, None, None],         # no such data column
            ["Bad", "x", 2, None, None, None],         # bad limit
            ["Stable", 9, 11, None, None, None],       # duplicate name
            ["Mismatch", 1, 2, None, 5, "imr"],        # imr with subgroups of 5
        ]
        rows_data = {"Data": rows, "Specs": specs}
        study = load_study(_xlsx(rows_data), "plant.xlsx")
        assert study.ok, study.error
        outcome = run_study(study.frame, study.specs, StudyOptions(), source_name=study.source_name)
        by_name = {}
        for result in outcome.results:
            by_name.setdefault(result.spec.name, []).append(result)
        assert by_name["Stable"][0].status is StudyStatus.CAPABLE
        assert by_name["Wide"][0].status in (StudyStatus.NOT_CAPABLE, StudyStatus.UNSTABLE)
        assert by_name["Wide"][0].governing_index < 1.0
        assert by_name["Singles"][0].status in (StudyStatus.CAPABLE, StudyStatus.MARGINAL)
        assert by_name["Short"][0].outcome.ok
        assert by_name["Short"][0].request is not None and len(by_name["Short"][0].request.values) == 30
        assert by_name["Ghost"][0].status is StudyStatus.FAILED
        assert "not found" in by_name["Ghost"][0].outcome.error
        assert by_name["Bad"][0].status is StudyStatus.FAILED
        assert by_name["Bad"][0].outcome.error == "Row 7: lsl 'x' is not a number."
        assert by_name["Stable"][1].status is StudyStatus.FAILED
        assert "Duplicate" in by_name["Stable"][1].outcome.error
        assert by_name["Mismatch"][0].status is StudyStatus.FAILED
        assert outcome.unspecified_columns == ("Extra",)
        assert outcome.ok

    def test_decimal_comma_csv_matches_the_same_numbers_in_excel(self):
        values = _readings(5, 10.0, 0.05, 30)
        comma = "Diameter\n" + "".join(f"{v}\n".replace(".", ",") for v in values)
        spec_csv = "characteristic;lsl;usl;subgroup_size\nDiameter;9,5;10,5;5\n"
        from_csv = load_study(_csv(comma), "d.csv", specs_data=_csv(spec_csv), specs_filename="s.csv")
        from_xlsx = load_study(
            _xlsx({"Data": [["Diameter"]] + [[v] for v in values],
                   "Specs": [["characteristic", "lsl", "usl", "subgroup_size"],
                             ["Diameter", 9.5, 10.5, 5]]}),
            "d.xlsx",
        )
        assert from_csv.ok and from_xlsx.ok, (from_csv.error, from_xlsx.error)
        a = run_study(from_csv.frame, from_csv.specs).results[0]
        b = run_study(from_xlsx.frame, from_xlsx.specs).results[0]
        assert a.status is b.status
        assert a.request == b.request

    def test_messy_customer_csv(self):
        data = _csv(
            "  Çap ;Boy\n"
            "10,1;50,2\n"
            "\n"
            "10,0;abc\n"
            ";50,0\n"
            "9,9;49,9\n"
            "10,2;50,1\n"
            "10,0;50,3\n"
        )
        specs = _csv("Karakteristik;ASL;ÜSL;Alt grup;Kart\nÇap;9,5;10,5;1;imr\nBoy;48;52;1;\n")
        study = load_study(data, "m.csv", specs_data=specs, specs_filename="s.csv")
        assert study.ok, study.error
        outcome = run_study(study.frame, study.specs, StudyOptions())
        assert outcome.ok
        cap, length = outcome.results
        assert cap.outcome.ok and length.outcome.ok
        assert len(cap.request.values) == 5          # one blank cell dropped
        assert len(length.request.values) == 5       # "abc" dropped


# ---------------------------------------------------------------------------
# Review round 1: no number is changed silently
# ---------------------------------------------------------------------------
def _single(study, name=None):
    outcome = run_study(study.frame, study.specs, StudyOptions())
    results = outcome.results if name is None else [r for r in outcome.results if r.spec.name == name]
    return results[0]


def _wave(n: int, base: float, step: float, mod: int = 11) -> list[float]:
    return [round(base + step * ((i * 7) % mod), 4) for i in range(n)]


class TestThousandsAndDecimals:
    """Decisions 1, 2 and 10: comma files are not converted; ambiguous cells warn."""

    US_MIXED = (
        "Torque,Batch\n998,0\n\"1,002\",1\n\"1,005\",2\n999,3\n997,4\n\"1,001\",5\n1000,6\n"
        "\"1,003\",7\n996,8\n999,9\n"
    )

    def test_us_style_thousands_in_a_comma_csv_are_not_divided(self):
        study = load_study(
            _csv(self.US_MIXED), "us_mixed.csv",
            specs_data=_csv("characteristic,lsl,usl,subgroup_size,chart\nTorque,990,1010,1,imr\n"),
            specs_filename="us_mixed_spec.csv",
        )
        assert study.ok, study.error
        assert study.frame["Torque"].tolist()[1] == "1,002"          # left as text
        result = _single(study)
        values = result.request.values
        assert 1.002 not in values and 1.005 not in values
        assert sorted(values) == [996.0, 997.0, 998.0, 999.0, 999.0, 1000.0]
        assert result.cleaning.report.n_input - result.cleaning.report.n_valid == 4   # the four "1,00x" texts
        assert not any("read as decimals" in w for w in study.warnings)

    def test_semicolon_file_converts_and_warns_once_per_column(self):
        text = "Torque;Other\n1,234;1,5\n2,345;1,6\n998;1,7\n"
        study = load_study(
            _csv(text), "d.csv", specs_data=_csv("characteristic;usl\nTorque;5\n"),
            specs_filename="s.csv",
        )
        assert study.ok
        assert study.frame["Torque"].tolist() == [1.234, 2.345, 998.0]   # read as decimals
        torque = [w for w in study.warnings if "Column 'Torque'" in w]
        assert len(torque) == 1
        assert "2 cell(s)" in torque[0] and "'1,234'" in torque[0] and "1.234" in torque[0]
        assert not any("Column 'Other'" in w for w in study.warnings)

    def test_dot_three_digits_warn_only_when_the_column_contradicts_itself(self):
        for sep in (";", "\t"):
            mixed = f"T{sep}U\n1.002{sep}1\n998{sep}2\n1.005{sep}3\n"
            study = load_study(
                _csv(mixed), "d.csv", specs_data=_csv("characteristic;usl\nT;5\n"),
                specs_filename="s.csv",
            )
            assert study.frame["T"].tolist() == [1.002, 998.0, 1.005]      # reading unchanged
            assert any("Column 'T'" in w and "'1.002'" in w and "point" in w for w in study.warnings)
            quiet = f"T{sep}U\n1.234{sep}1\n2.5{sep}2\n"
            study = load_study(
                _csv(quiet), "d.csv", specs_data=_csv("characteristic;usl\nT;5\n"),
                specs_filename="s.csv",
            )
            assert study.frame["T"].tolist() == [1.234, 2.5]
            assert not any("Column 'T'" in w for w in study.warnings)
        comma = load_study(
            _csv("T,U\n1.002,1\n998,2\n"), "d.csv", specs_data=_csv("characteristic;usl\nT;5\n"),
            specs_filename="s.csv",
        )
        assert comma.frame["T"].tolist() == [1.002, 998.0]
        assert not any("Column 'T'" in w for w in comma.warnings)

    def test_three_decimal_measurements_alone_do_not_warn(self):
        # review round 1 addendum, decision 2': 9,980 and 25,004 are ordinary measurements
        text = "A;B\n9,980;25,004\n9,982;25,001\n9,975;24,998\n"
        study = load_study(
            _csv(text), "d.csv", specs_data=_csv("characteristic;usl\nA;11\n"), specs_filename="s.csv"
        )
        assert study.frame["A"].tolist() == [9.98, 9.982, 9.975]
        assert study.frame["B"].tolist() == [25.004, 25.001, 24.998]
        assert study.warnings == ()
        excel = load_study(
            _xlsx({"Data": [["A"], ["9,980"], ["9,982"], ["9,975"]],
                   "Specs": [["characteristic", "usl"], ["A", 11]]}),
            "d.xlsx",
        )
        assert excel.frame["A"].tolist() == [9.98, 9.982, 9.975]
        assert excel.warnings == ()

    def test_column_mixing_plain_numbers_and_thousands_style_warns(self):
        # 998 next to 1,002: one of the two readings is wrong
        text = "Torque;U\n998;1\n1,002;2\n999;3\n1,005;4\n"
        study = load_study(
            _csv(text), "d.csv", specs_data=_csv("characteristic;usl\nTorque;5\n"),
            specs_filename="s.csv",
        )
        assert study.frame["Torque"].tolist() == [998.0, 1.002, 999.0, 1.005]
        warnings = [w for w in study.warnings if "Column 'Torque'" in w]
        assert len(warnings) == 1 and "2 cell(s)" in warnings[0] and "1.002" in warnings[0]

    def test_excel_text_cells_contradiction_and_quiet_case(self):
        mixed = _xlsx({"Data": [["T"], [998], ["1,002"], ["999"], ["1,005"]],
                       "Specs": [["characteristic", "usl"], ["T", 9]]})
        study = load_study(mixed, "d.xlsx")
        assert study.frame["T"].tolist() == [998.0, 1.002, 999.0, 1.005]
        warnings = [w for w in study.warnings if "Column 'T'" in w]
        assert len(warnings) == 1 and "2 cell(s)" in warnings[0]
        quiet = _xlsx({"Data": [["T"], ["1,234"], ["2,5"]],
                       "Specs": [["characteristic", "usl"], ["T", 9]]})
        study = load_study(quiet, "d.xlsx")
        assert study.frame["T"].tolist() == [1.234, 2.5]
        assert study.warnings == ()

    def test_unambiguous_decimal_commas_do_not_warn(self):
        study = load_study(
            _csv("T;U\n1,5;1,25\n2,5;1,75\n"), "d.csv",
            specs_data=_csv("characteristic;usl\nT;5\n"), specs_filename="s.csv",
        )
        assert study.warnings == ()

    def test_sign_and_unicode_minus_in_data_cells(self):
        frame = read_table(_csv("a;b\n+12,5;−12,5\n-3,5;−3.5\n+4.5;7\n"), "d.csv")
        assert frame["a"].tolist() == [12.5, -3.5, 4.5]
        assert frame["b"].tolist() == [-12.5, -3.5, 7.0]
        excel = read_table(_xlsx({"S": [["a"], ["+12,5"], ["−12,5"]]}), "d.xlsx")
        assert excel["a"].tolist() == [12.5, -12.5]
        # comma file: the comma cell is still text
        quoted = read_table(_csv('a,b\n"+12,5",1\n'), "d.csv")
        assert quoted["a"].tolist() == ["+12,5"]

    def test_signs_in_specification_cells(self):
        (spec,), errors, _ = parse_specs(
            _spec_frame("characteristic;lsl;usl;nominal\nA;−9,5;+10,5;+0\n")
        )
        assert errors == [] and (spec.lsl, spec.usl, spec.nominal) == (-9.5, 10.5, 0.0)


class TestToleranceColumns:
    """Decisions 3, 4, 5 and 11."""

    # the sign headers of decision 3 are rows of TOLERANCE_HEADERS (one table for the rule)

    def test_unit_suffix_in_headers(self):
        mapping = {
            "LSL (mm)": "lsl", "USL [mm]": "usl", "n (adet)": "subgroup_size",
            "Nominal (mm)": "nominal", "ASL (mm) [ölçü]": "lsl", "Karakteristik (adı)": "characteristic",
            "Tolerans (mm)": "tol",
        }
        for header, key in mapping.items():
            assert study_loader._map_header(header) == key, header
        assert study_loader._map_header("(mm)") is None
        text = "Karakteristik;ASL (mm);ÜSL [mm];Alt grup (adet)\nÇap;9,5;10,5;5\n"
        (spec,), errors, warnings = parse_specs(_spec_frame(text))
        assert errors == [] and warnings == []
        assert (spec.lsl, spec.usl, spec.subgroup_size) == (9.5, 10.5, 5)

    def test_plus_minus_header_is_symmetric_end_to_end(self):
        data = "D\n" + "".join(f"{v}\n".replace(".", ",") for v in _wave(40, 10.0, 0.01))
        results = {}
        for header in ("Tolerance (+/-)", "Tolerans ±", "Tol. +/-"):
            study = load_study(
                _csv(data), "d.csv",
                specs_data=_csv(f"characteristic;nominal;{header};n\nD;10,12;0,2;1\n"),
                specs_filename="s.csv",
            )
            assert study.ok and study.warnings == (), (header, study.warnings)
            (spec,) = study.specs
            assert (spec.lsl, spec.usl) == pytest.approx((9.92, 10.32)), header
            results[header] = _single(study)
        explicit = load_study(
            _csv(data), "d.csv",
            specs_data=_csv("characteristic;lsl;usl;n\nD;9,92;10,32;1\n"), specs_filename="s.csv",
        )
        reference = _single(explicit)
        for header, result in results.items():
            assert result.status is reference.status, header
            assert result.governing_index == pytest.approx(reference.governing_index), header
        # the two-sided limit is what makes the process incapable: a one-sided USL would say capable
        assert reference.status is not StudyStatus.CAPABLE

    def test_signed_deviations_end_to_end(self):
        # shaft 10 f7: upper deviation -0.013, lower -0.028 -> 9.972 .. 9.987
        data = "Mil\n" + "".join(f"{v:.3f}\n".replace(".", ",") for v in _wave(40, 9.98, 0.001))
        spec_text = "characteristic;nominal;Üst tolerans;Alt tolerans;n\nMil;10;-0,013;-0,028;1\n"
        study = load_study(_csv(data), "m.csv", specs_data=_csv(spec_text), specs_filename="s.csv")
        assert study.ok, study.error
        (spec,) = study.specs
        assert (spec.lsl, spec.usl) == pytest.approx((9.972, 9.987))
        assert any("Row 2" in w and "LSL 9.972" in w and "USL 9.987" in w for w in study.warnings)
        explicit = load_study(
            _csv(data), "m.csv",
            specs_data=_csv("characteristic;lsl;usl;n\nMil;9,972;9,987;1\n"), specs_filename="s.csv",
        )
        a, b = _single(study), _single(explicit)
        assert a.status is b.status
        assert a.governing_index == pytest.approx(b.governing_index)
        assert a.governing_index < 0.5               # not the ~0.95 of limits 9.972 .. 10.013

    def test_plain_positive_minus_tolerance_is_a_size(self):
        (spec,), errors, warnings = parse_specs(_spec_frame(
            "characteristic;nominal;tol_plus;tol_minus\nA;10;0,02;0,03\n"))
        assert errors == [] and warnings == []
        assert (spec.lsl, spec.usl) == pytest.approx((9.97, 10.02))

    def test_zero_minus_tolerance_and_signed_cases(self):
        # text cells, as the loader gets them from a specification file (the sign survives)
        frame = pd.DataFrame({
            "characteristic": ["A", "B", "C"],
            "nominal": ["10", "10", "10"],
            "tol_plus": ["0,02", "0,02", "0,02"],
            "tol_minus": ["0", "-0,01", "+0,01"],
        })
        specs, errors, warnings = parse_specs(frame)
        assert [(s.lsl, s.usl) for s in specs[:2]] == [
            pytest.approx((10.0, 10.02)), pytest.approx((9.99, 10.02))]
        # second review G3: an explicit '+' on a positive lower tolerance may mean a fit
        # above the nominal; no limits are guessed (it was subtracted with a warning)
        assert (specs[2].lsl, specs[2].usl) == (None, None)
        assert errors == [specs[2].error] and specs[2].error.startswith("Row 4:")
        assert "plus sign" in specs[2].error
        assert warnings == ["Row 2: Nominal sits exactly on the LSL."]   # G6b

    def test_specification_file_keeps_the_plus_sign(self):
        data = _csv("A\n1\n2\n")
        specs = _csv("characteristic;nominal;tol_plus;tol_minus\nA;10;0,02;+0,01\n")
        study = load_study(data, "d.csv", specs_data=specs, specs_filename="s.csv")
        assert study.specs[0].lsl is None   # second review G3: not guessed, a row error
        assert any(w.startswith("Row 2:") and "plus sign" in w for w in study.warnings)

    def test_nominal_outside_derived_limits_is_dropped_with_a_warning(self):
        # a shaft fit: the nominal size lies outside the tolerance zone
        (spec,), errors, warnings = parse_specs(pd.DataFrame({
            "characteristic": ["Mil"], "nominal": ["10"], "tol_plus": ["-0,013"], "tol_minus": ["-0,028"]}))
        assert errors == []
        assert spec.nominal is None and (spec.lsl, spec.usl) == pytest.approx((9.972, 9.987))
        assert any("nominal 10" in w and "outside" in w for w in warnings)
        # explicit limits with a nominal outside them are the customer's contradiction: kept as given
        (explicit,), _, _ = parse_specs(pd.DataFrame({
            "characteristic": ["X"], "nominal": ["10"], "lsl": ["9,9"], "usl": ["9,95"]}))
        assert explicit.nominal == 10.0

    def test_inverted_derived_limits_are_a_row_error(self):
        specs, errors, _ = parse_specs(_spec_frame(
            "characteristic;nominal;tol_plus;tol_minus\nA;10;-0,5;0,1\nB;10;0,5;0,1\n"))
        assert specs[0].error and "not below USL" in specs[0].error
        assert errors == [specs[0].error] and specs[1].error is None
        assert specs[0].name == "A" and len(specs) == 2

    def test_explicit_limit_conflicting_with_tolerance_wins_with_a_warning(self):
        specs, errors, warnings = parse_specs(_spec_frame(
            "characteristic;nominal;lsl;usl;tol\n"
            "A;10;9;;0,5\n"              # lsl differs (9.5): explicit used, usl derived
            "B;10;9,5;10,5;0,5\n"        # same: no warning
        ))
        assert errors == []
        assert (specs[0].lsl, specs[0].usl) == (9.0, pytest.approx(10.5))
        assert (specs[1].lsl, specs[1].usl) == (9.5, 10.5)
        assert len(warnings) == 1 and warnings[0].startswith("Row 2:") and "lsl" in warnings[0]
        assert "9" in warnings[0] and "9.5" in warnings[0]


class TestBlankRows:
    """Decision 6: a blank line between data is a blank row, as in Excel."""

    VALUES = [10.0, 10.07, 10.03, 10.1, 10.06, 10.02, 10.09, None, 10.05, 10.01, 10.08, 10.04,
              10.0, 10.07, 10.03, 10.1, 10.06, 10.02, 10.09, 10.05, 10.01, 10.08, 10.04, 10.0, 10.02]
    SPEC = "characteristic;lsl;usl;subgroup_size;chart\nD;9,8;10,3;5;xbar_r\n"

    def _csv_text(self):
        return "D\n" + "".join("\n" if v is None else f"{v}\n" for v in self.VALUES)

    def test_csv_and_excel_give_identical_subgroups(self):
        from_csv = load_study(
            _csv(self._csv_text()), "blank_row.csv", specs_data=_csv(self.SPEC), specs_filename="s.csv"
        )
        from_xlsx = load_study(
            _xlsx({"Data": [["D"]] + [[v] for v in self.VALUES], "Specs": [
                ["characteristic", "lsl", "usl", "subgroup_size", "chart"],
                ["D", 9.8, 10.3, 5, "xbar_r"]]}),
            "blank_row.xlsx",
        )
        assert from_csv.ok and from_xlsx.ok
        assert len(from_csv.frame) == len(from_xlsx.frame) == 25
        a, b = _single(from_csv), _single(from_xlsx)
        assert a.request == b.request
        assert a.dropped_subgroups == b.dropped_subgroups
        assert a.dropped_subgroups and a.dropped_subgroups[0] == (5, 9)   # the block with the blank
        assert len(a.request.values) == 20
        assert a.governing_index == pytest.approx(b.governing_index)

    def test_leading_and_trailing_blank_lines_are_trimmed(self):
        frame = read_table(_csv("\n\nD\n1\n2\n\n3\n\n\n"), "d.csv")
        assert list(frame.columns) == ["D"]
        assert [bool(np.isnan(v)) for v in frame["D"]] == [False, False, True, False]

    def test_blank_line_between_two_columns_of_data(self):
        frame = read_table(_csv("a;b\n1;2\n\n3;4\n"), "d.csv")
        assert len(frame) == 3 and bool(np.isnan(frame["a"][1])) and bool(np.isnan(frame["b"][1]))


class TestPhysicalRowNumbers:
    """Decision 7."""

    def test_csv_with_blank_lines(self):
        text = "characteristic;lsl;usl\n\nA;9;10\n\nB;abc;10\n"
        (a, b), errors, _ = parse_specs(read_table(_csv(text), "s.csv"))
        assert a.error is None
        assert b.error == "Row 5: lsl 'abc' is not a number." and errors == [b.error]

    def test_csv_blank_lines_before_the_header(self):
        text = "\n\ncharacteristic;lsl;usl\nA;x;10\n"
        (a,), errors, _ = parse_specs(read_table(_csv(text), "s.csv"))
        assert a.error == "Row 4: lsl 'x' is not a number."

    def test_multi_line_quoted_record_counts_where_it_starts(self):
        text = 'characteristic;lsl;usl\n"A\nsecond line";9;10\nB;abc;10\n'
        (a, b), errors, _ = parse_specs(read_table(_csv(text), "s.csv"))
        assert a.error is None and b.error == "Row 4: lsl 'abc' is not a number."

    def test_excel_sheet_row_numbers(self):
        for rows, expected in (
            ([[None], [None], ["characteristic", "lsl"], ["A", 1], [None, None], ["B", "abc"]], 6),
            ([["characteristic", "lsl"], ["A", 1], [None, None], ["B", "abc"]], 4),
        ):
            data = _xlsx({"Data": _data_rows(), "Specs": rows})
            study = load_study(data, "d.xlsx")
            bad = [s for s in study.specs if s.error]
            assert len(bad) == 1 and bad[0].error == f"Row {expected}: lsl 'abc' is not a number."

    def test_nameless_row_warning_uses_the_physical_row(self):
        text = "characteristic;usl\n\nA;1\n;5\n"
        _, _, warnings = parse_specs(read_table(_csv(text), "s.csv"))
        assert warnings == ["Row 4: has no characteristic name and was skipped."]

    def test_data_line_error_uses_the_physical_line(self):
        with pytest.raises(ValueError, match="Line 4 of"):
            read_table(_csv("a;b\n1;2\n\n1;2;3\n"), "d.csv")


class TestDelimiterChoice:
    """Decision 8."""

    def test_semicolon_header_beats_equal_comma_counts(self):
        text = (
            "Çap, mm;Boy, mm\n12,5;12,6\n13,7;13,3;\n11,6;12,4\n12,9;11,8\n13,1;12,2\n"
        )
        study = load_study(
            _csv(text), "ragged.csv", specs_data=_csv("characteristic;lsl;usl\nÇap, mm;10;15\n"),
            specs_filename="s.csv",
        )
        assert study.ok, study.error
        assert list(study.frame.columns) == ["Çap, mm", "Boy, mm"]
        assert study.frame["Çap, mm"].tolist() == [12.5, 13.7, 11.6, 12.9, 13.1]
        assert _single(study).request is not None

    def test_two_column_whole_numbers_with_a_comma_warn(self):
        text = "Çap,mm\n" + "".join(f"{v},{w}\n" for v, w in ((12, 5), (13, 7), (11, 6), (12, 9)))
        study = load_study(
            _csv(text), "k1b.csv", specs_data=_csv("characteristic;lsl;usl\nÇap;10;15\n"),
            specs_filename="s.csv",
        )
        assert study.ok
        assert list(study.frame.columns) == ["Çap", "mm"]
        warning = next(w for w in study.warnings if "two columns" in w)
        assert "'Çap'" in warning and "'mm'" in warning and "decimal commas" in warning

    def test_no_such_warning_for_other_comma_files(self):
        for text in ("a,b\n1.5,2\n2,3\n", "a,b,c\n1,2,3\n4,5,6\n", "a,b\n1,x\n2,y\n", "a;b\n1;2\n"):
            study = load_study(
                _csv(text), "d.csv", specs_data=_csv("characteristic;usl\na;5\n"),
                specs_filename="s.csv",
            )
            assert not any("two columns" in w for w in study.warnings), text

    def test_single_column_stays_single(self):
        frame = read_table(_csv("Çap\n12,5\n13,7\n"), "d.csv")
        assert list(frame.columns) == ["Çap"] and frame["Çap"].tolist() == [12.5, 13.7]


class TestSizeLimitsAreEnforcedWhileReading:
    """Decision 9. The limits are lowered in the test; no big file is made."""

    def _sparse_workbook(self, rows: int, columns: int) -> bytes:
        book = Workbook()
        sheet = book.active
        sheet.title = "Data"
        sheet["A1"] = "x"
        sheet.cell(row=rows, column=columns, value=1)       # far corner: huge declared range
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def test_sparse_sheet_is_stopped_early_with_small_memory(self, monkeypatch):
        import time
        import tracemalloc

        blob = self._sparse_workbook(12_000, 1_000)
        assert len(blob) < 20_000                                 # a tiny file, 12 M cells declared
        monkeypatch.setattr(study_loader, "MAX_CELLS", 200_000)
        tracemalloc.start()
        started = time.perf_counter()
        study = load_study(blob, "sparse.xlsx", specs_data=_csv("characteristic\nx\n"),
                           specs_filename="s.csv")
        elapsed = time.perf_counter() - started
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert not study.ok and "too large" in study.error and "200000" in study.error
        assert peak < 40 * 1024 * 1024, peak
        assert elapsed < 10

    def test_limit_applies_to_a_specification_sheet_too(self, monkeypatch):
        monkeypatch.setattr(study_loader, "MAX_CELLS", 5_000)
        book = Workbook()
        data = book.active
        data.title = "Data"
        data.append(["x"])
        data.append([1])
        specs = book.create_sheet("Specs")
        specs["A1"] = "characteristic"
        specs.cell(row=100, column=100, value="far")
        buffer = io.BytesIO()
        book.save(buffer)
        study = load_study(buffer.getvalue(), "d.xlsx")
        assert not study.ok and "too large" in study.error and "Specs" in study.error

    def test_wide_excel_sheet_column_limit(self, monkeypatch):
        monkeypatch.setattr(study_loader, "MAX_COLUMNS", 20)
        blob = _xlsx({"Data": [[f"c{i}" for i in range(30)], list(range(30))]})
        with pytest.raises(ValueError, match="more than 20 columns"):
            read_table(blob, "w.xlsx")

    def test_wide_text_table_column_and_row_limits(self, monkeypatch):
        monkeypatch.setattr(study_loader, "MAX_COLUMNS", 20)
        wide = ";".join(f"c{i}" for i in range(30)) + "\n" + ";".join("1" for _ in range(30)) + "\n"
        with pytest.raises(ValueError, match="more than 20 columns"):
            read_table(_csv(wide), "w.csv")
        monkeypatch.setattr(study_loader, "MAX_ROWS", 10)
        with pytest.raises(ValueError, match="more than 10 rows"):
            read_table(_csv("a\n" + "1\n" * 30), "t.csv")

    def test_default_limits_accept_a_normal_wide_table(self):
        names = [f"c{i}" for i in range(1_500)]
        text = ";".join(names) + "\n" + "\n".join(";".join("1,5" for _ in names) for _ in range(5)) + "\n"
        frame = read_table(_csv(text), "w.csv")
        assert frame.shape == (5, 1_500) and frame["c7"].tolist() == [1.5] * 5


# ---------------------------------------------------------------------------
# Review round 2
# ---------------------------------------------------------------------------
_HY, _NBH, _FIG, _EN, _EM, _MINUS, _SMALL, _FULL = (
    "‐", "‑", "‒", "–", "—", "−", "﹣", "－"
)

# Decisions 3, 11, 24, 25 and 26: every tolerance header the review rounds tried, with the
# field it must map to, plus the non-tolerance names that must not move. One table, one rule.
TOLERANCE_HEADERS = [
    # no direction word, no sign: symmetric
    ("Tol", "tol"), ("TOL", "tol"), ("Tol.", "tol"), ("T o l", "tol"), ("Tolerance", "tol"),
    ("  Tolerance  ", "tol"), ("Tolerans", "tol"), ("TOLERANS", "tol"), ("Tol ()", "tol"),
    ("Tol ∓", "tol"),
    # no direction word, plus and minus: symmetric
    ("Tol +/-", "tol"), ("Tol. +/-", "tol"), ("Tol +-", "tol"), ("Tol. (±)", "tol"),
    ("Tolerans ±", "tol"), ("Tolerans (±)", "tol"), ("Tolerans +/−", "tol"), ("Tol +/−", "tol"),
    ("Tol +/–", "tol"), ("Tol +/—", "tol"), ("Tol –/+", "tol"), ("+/– Tol", "tol"),
    ("Tol (+/–)", "tol"), ("Tol (+/-)", "tol"), ("Tol (±)", "tol"), ("Tol [+/-]", "tol"),
    ("Tol ( + / - )", "tol"), ("Tolerance (+/-)", "tol"), ("Tol (+/-) [mm]", "tol"),
    ("Tol (+/- mm)", "tol"), ("Tol (± mm)", "tol"), ("Tol +/- (mm)", "tol"), ("Tol (mm) +/-", "tol"),
    ("Tol (+-)", "tol"), ("Tol (-+)", "tol"), ("Tol (+ / -)", "tol"), ("Tol (+" + _HY + ")", "tol"),
    ("Tol (+/" + _FULL + ")", "tol"),
    ("+/-", "tol"), ("±", "tol"), ("(+/-)", "tol"), ("[±]", "tol"), ("+ / -", "tol"),
    ("+/–", "tol"), ("+/−", "tol"), ("(+/- mm)", "tol"),
    # decision 25: every dash-like character is a minus
    ("Tol +/" + _HY, "tol"), ("Tol +/" + _NBH, "tol"), ("Tol +/" + _FIG, "tol"),
    ("Tol +/" + _SMALL, "tol"), ("Tol +/" + _FULL, "tol"), ("Tol (+/" + _HY + ")", "tol"),
    # no direction word, a unit in brackets: the unit's dash is not a sign, so symmetric
    ("Tolerance (mm)", "tol"), ("Tolerans (mm)", "tol"), ("Tolerance (N-m)", "tol"),
    ("Tolerance (N - m)", "tol"), ("Tolerance [N - m]", "tol"), ("Tolerance [N-m]", "tol"),
    ("Tolerance (lbf-in)", "tol"), ("Tolerance (kg-m)", "tol"), ("Tolerance (10^-3 mm)", "tol"),
    ("Tolerance (x10-3)", "tol"), ("Tolerance (%)", "tol"),
    # no direction word, plus only
    ("+Tol", "tol_plus"), ("+ Tol", "tol_plus"), ("Tol+", "tol_plus"), ("Tol +", "tol_plus"),
    ("Tol (+)", "tol_plus"), ("Tol(+)", "tol_plus"), ("Tol [+]", "tol_plus"), ("Tol ( + )", "tol_plus"),
    ("Tolerance (+)", "tol_plus"), ("Tolerans (+)", "tol_plus"), ("Tolerance +", "tol_plus"),
    ("Tol (+ve)", "tol_plus"), ("Tol (+mm)", "tol_plus"), ("Tol (+ mm)", "tol_plus"),
    ("Tol (+, mm)", "tol_plus"), ("Tol [+ mm]", "tol_plus"), ("Tol (mm, +)", "tol_plus"),
    ("Tol (+ only)", "tol_plus"), ("Tol (+0.1)", "tol_plus"), ("Tol + (mm)", "tol_plus"),
    ("Tol (+) [mm]", "tol_plus"), ("Tol (mm) +", "tol_plus"),
    # no direction word, minus only (any dash)
    ("-Tol", "tol_minus"), ("- Tol", "tol_minus"), ("Tol-", "tol_minus"), ("Tol -", "tol_minus"),
    ("Tol –", "tol_minus"), ("Tol —", "tol_minus"), ("Tol −", "tol_minus"), ("–Tol", "tol_minus"),
    ("— Tol", "tol_minus"), ("Tol" + _EN, "tol_minus"), ("Tol " + _HY, "tol_minus"),
    ("Tol " + _NBH, "tol_minus"), ("Tol " + _FULL, "tol_minus"), ("Tol " + _SMALL, "tol_minus"),
    ("Tol (-)", "tol_minus"), ("Tol (–)", "tol_minus"), ("Tol (—)", "tol_minus"),
    ("Tol (−)", "tol_minus"), ("Tol [-]", "tol_minus"), ("Tol ( - )", "tol_minus"),
    ("Tolerance -", "tol_minus"), ("Tolerans –", "tol_minus"),
    ("Tol (-ve)", "tol_minus"), ("Tol (-mm)", "tol_minus"), ("Tol (- mm)", "tol_minus"),
    ("Tol (-, mm)", "tol_minus"), ("Tolerance (- mm)", "tol_minus"), ("Tolerance (mm/-)", "tol_minus"),
    ("Tol (-0,05)", "tol_minus"), ("Tol (-) (N-m)", "tol_minus"), ("Tol - (mm)", "tol_minus"),
    ("Tol (mm) -", "tol_minus"), ("Tol(mm)-", "tol_minus"), ("Tol-(mm)", "tol_minus"),
    ("Tolerance - (mm)", "tol_minus"), ("Tolerance – (mm)", "tol_minus"),
    ("Tolerance — [mm]", "tol_minus"), ("Tol – (mm)", "tol_minus"),
    # direction word: upper side, signs agree or are absent
    ("Üst Tolerans", "tol_plus"), ("ÜST TOLERANS", "tol_plus"), ("Ust Tolerans", "tol_plus"),
    ("Üst Tol", "tol_plus"), ("Üst Tol.", "tol_plus"), ("Üst Tol (+)", "tol_plus"),
    ("Üst-Tolerans", "tol_plus"), ("ÜST-TOLERANS", "tol_plus"), ("Üst-Tol", "tol_plus"),
    ("üst-tol", "tol_plus"), ("Ust-Tol", "tol_plus"),
    ("Üst" + _EN + "Tolerans", "tol_plus"), ("Üst " + _EN + " Tolerans", "tol_plus"),
    ("Tolerans" + _EN + "Üst", "tol_plus"),
    ("Üst Tolerans (lbf-in)", "tol_plus"), ("Üst Tolerans (mm)", "tol_plus"),
    ("Üst Tolerans (N - m)", "tol_plus"),
    ("Artı Tolerans", "tol_plus"), ("Artı-Tolerans", "tol_plus"), ("ARTI-TOLERANS", "tol_plus"),
    ("Tol Plus", "tol_plus"), ("Tol-Plus", "tol_plus"), ("Tol_Plus", "tol_plus"),
    ("Tol" + _EN + "Plus", "tol_plus"), ("Tol - Plus", "tol_plus"),
    ("Upper Tol", "tol_plus"), ("UPPER TOL", "tol_plus"), ("Upper_Tol", "tol_plus"),
    ("Upper-Tol", "tol_plus"), ("UpperTol", "tol_plus"), ("Upper Tol.", "tol_plus"),
    ("Upper Tolerance", "tol_plus"), ("Upper-Tolerance", "tol_plus"), ("Uppertolerance", "tol_plus"),
    ("Tol Upper", "tol_plus"), ("Tol. Upper", "tol_plus"), ("TOLUPPER", "tol_plus"),
    ("Upper Tol (mm)", "tol_plus"), ("tol upper (mm)", "tol_plus"), ("Upper Tol +", "tol_plus"),
    ("Upper Tolerance (+)", "tol_plus"),
    ("Tolerance Upper", "tol_plus"), ("Tolerance (Upper)", "tol_plus"), ("Tol (Upper)", "tol_plus"),
    ("Tol (üst)", "tol_plus"), ("Tol (plus)", "tol_plus"), ("Plus Tol", "tol_plus"),
    ("Tolerance Plus", "tol_plus"),
    # direction word: lower side, signs agree or are absent
    ("Alt Tolerans", "tol_minus"), ("Alt Tol (-)", "tol_minus"), ("ALT TOL", "tol_minus"),
    ("Alt Tol.", "tol_minus"), ("Alt-Tolerans", "tol_minus"), ("Alt" + _EM + "Tol", "tol_minus"),
    ("Eksi Tolerans", "tol_minus"), ("Eksi-Tolerans", "tol_minus"), ("EKSİ-TOLERANS", "tol_minus"),
    ("Tol Minus", "tol_minus"), ("TOL MINUS", "tol_minus"), ("Tol-Minus", "tol_minus"),
    ("Lower Tol", "tol_minus"), ("LOWER TOL", "tol_minus"), ("Lower Tolerance", "tol_minus"),
    ("Lower-Tolerance", "tol_minus"), ("lowertol", "tol_minus"), ("Tol Lower", "tol_minus"),
    ("Tol. Lower", "tol_minus"), ("Lower Tol [mm]", "tol_minus"), ("Lower Tol -", "tol_minus"),
    ("Lower Tol –", "tol_minus"), ("Lower Tolerance (-)", "tol_minus"),
    ("Tolerance Lower", "tol_minus"), ("Tolerance (Lower)", "tol_minus"), ("Tol [Lower]", "tol_minus"),
    ("Tol (alt)", "tol_minus"), ("Tol (minus)", "tol_minus"), ("Minus Tol", "tol_minus"),
    ("Tolerance Minus", "tol_minus"), ("Alt Tolerans (N - m)", "tol_minus"),
    # direction word against the signs: the word wins (a warning is written, see below)
    ("Üst Tol (-)", "tol_plus"), ("Üst Tolerans (-)", "tol_plus"), ("Upper Tol (-)", "tol_plus"),
    ("Üst Tol (+/-)", "tol_plus"), ("Üst Tolerans (+/-)", "tol_plus"), ("Upper Tol (+/-)", "tol_plus"),
    ("Alt Tolerans (+)", "tol_minus"), ("Lower Tol (+)", "tol_minus"), ("Lower Tol ±", "tol_minus"),
    # both side words in brackets: the ± in words, symmetric
    ("Tol (plus/minus)", "tol"), ("Tolerance (plus-minus)", "tol"), ("Tolerans (artı/eksi)", "tol"),
    ("Tol (alt/üst)", "tol"), ("Tolerance (Upper/Lower)", "tol"),
    # both side words in the name, or a bracket against the name: not recognised (a warning)
    ("Upper/Lower Tol", None), ("Tol Upper/Lower", None), ("Tolerance Plus/Minus", None),
    ("Plus/Minus Tol", None), ("Tolerance Upper/Lower", None), ("Üst Tolerans (alt)", None),
    # decision 28: max, min, limit, total, range... anywhere: not recognised (a warning, no guess)
    ("Tol (min)", None), ("Tol (max)", None), ("Tol (maks)", None), ("Tolerance (Max)", None),
    ("Tolerance (Min)", None), ("Tolerance (Upper Limit)", None), ("Tolerance (Lower Limit)", None),
    ("Tolerance (upper limit)", None), ("Tolerans (üst sınır)", None), ("Tolerans (alt sınırı)", None),
    ("Tolerans (Limiti)", None), ("Tol (limit)", None), ("Tol (total)", None),
    ("Tolerance (total)", None), ("Tol (toplam)", None), ("Tolerans (toplam)", None),
    ("Tol (range)", None), ("Tolerance (range)", None), ("Min Tol", None),
    ("Üst Tolerans (max)", None), ("Tol (mm, max)", None), ("Tol (+) [min]", None),
    ("TOL (MAKS)", None), ("Tolerans (ÜST SINIR)", None),
    # decision 31: more plus and minus glyphs
    ("Tol ＋", "tol_plus"), ("Tol ﹢", "tol_plus"), ("Tol⁺", "tol_plus"),
    ("Tol ₊", "tol_plus"), ("Tol ⁻", "tol_minus"), ("Tol ₋", "tol_minus"),
    ("Tol ＋/－", "tol"), ("Tol +/⁻", "tol"), ("Tol ➕", "tol_plus"),
    ("Tol ➖", "tol_minus"), ("Tolerance (10⁻³ mm)", "tol"), ("Tolerance (mm⁻¹)", "tol"),
    # decision 29: a dash between the name and the unit is read as a minus (a warning when alone)
    ("Tolerance — (mm)", "tol_minus"), ("Tolerans - (mm)", "tol_minus"), ("Tol – [mm]", "tol_minus"),
    ("Tolerans – (µm)", "tol_minus"), ("Tol - [µm]", "tol_minus"), ("Upper Tol – (mm)", "tol_plus"),
    ("Lower Tol – (mm)", "tol_minus"), ("Üst Tolerans - (mm)", "tol_plus"),
    # closing patch, A-1: a dotted abbreviation before the dash is a name too (as without the dot)
    ("Tol. – (mm)", "tol_minus"), ("Tol. – [µm]", "tol_minus"), ("Tol. - (mm)", "tol_minus"),
    ("TOL. – (MM)", "tol_minus"), ("Tolerans. - (mm)", "tol_minus"), ("Tol.- (mm)", "tol_minus"),
    ("Tol – (mm)", "tol_minus"), ("Üst Tol. – (mm)", "tol_plus"), ("Alt Tol. – (mm)", "tol_minus"),
    # A-2: long and plural forms of the unsure words: not recognised
    ("Tolerance (Minimum)", None), ("Tolerance (Maximum)", None), ("Tolerans (maksimum)", None),
    ("Tolerans (minimum)", None), ("Tolerance (Upper Limits)", None), ("Tolerance (Lower Limits)", None),
    ("Tol (limitler)", None), ("Tolerans (sınırlar)", None), ("Tolerans (sınırları)", None),
    ("Tolerans (aralık)", None), ("Tolerans (aralığı)", None), ("TOLERANS (ARALIĞI)", None),
    ("Tolerans (ÜST SINIRLAR)", None),
    # B-1: "min" that is part of a unit is not an unsure word; a bare "min" still is
    ("Tol (1/min)", "tol"), ("Tol (m/min)", "tol"), ("Tol (l/min)", "tol"), ("Tol (mm/min)", "tol"),
    ("Tol (U/min)", "tol"), ("Tol (min-1)", "tol"), ("Tol (min⁻¹)", "tol"), ("Tol (min^-1)", "tol"),
    ("Tolerance (N·min)", "tol"), ("Tol [1/min]", "tol"),
    ("Tol (min)", None), ("Tol Min", None), ("Tol (min.)", None), ("Tol (max/min)", None),
    ("Tol (min-10)", None), ("Tolerance (Minimum/min)", None),
    # B-2: one-sided wording, or two signed numbers in a bracket: not recognised (no invented limit)
    ("Tol (unilateral)", None), ("Tolerance (one-sided)", None), ("Tolerance (one sided)", None),
    ("Tolerans (tek taraflı)", None), ("Tolerans (tek yönlü)", None), ("Tolerance (two-sided)", None),
    ("Tol (+0/-0.2)", None), ("Tol (+0.1/-0.2)", None), ("Tol (-0.1/+0.2)", None),
    ("Tol (+0,1 / -0,2)", None), ("Tol (＋0.1/－0.2)", None),
    ("Tol (±0.1)", "tol"), ("Tol (+0.1)", "tol_plus"), ("Tolerance (-0.05)", "tol_minus"),
    ("Tol (+/- 0.1)", "tol"), ("Tol (bilateral)", "tol"), ("Tolerance (per side)", "tol"),
    ("Tolerans (çift yönlü)", "tol"),
    # decision 30 (headers longer than 256 characters): TestLongHeaders
    # not tolerance columns: unchanged
    ("LSL", "lsl"), ("LSL (mm)", "lsl"), ("LSL (-)", "lsl"), ("LSL –", "lsl"), ("ASL", "lsl"),
    ("Alt Limit", "lsl"), ("Min", "lsl"), ("USL", "usl"), ("USL [mm]", "usl"), ("USL (+)", "usl"),
    ("USL –", "usl"), ("USL (Upper Tol)", "usl"), ("Üst Limit", "usl"), ("Max", "usl"),
    ("Nominal", "nominal"), ("Nominal (+/-)", "nominal"), ("Nominal –", "nominal"),
    ("Hedef (-)", "nominal"), ("Target", "nominal"), ("Unit (+/-)", "unit"), ("Birim", "unit"),
    ("n", "subgroup_size"), ("N", "subgroup_size"), ("n (-)", "subgroup_size"),
    ("n (adet)", "subgroup_size"), ("Alt Grup", "subgroup_size"),
    ("Altgrup Büyüklüğü", "subgroup_size"), ("Sub-group Size", "subgroup_size"),
    ("Chart", "chart"), ("Chart (-)", "chart"), ("Characteristic", "characteristic"),
    ("Karakteristik (adı)", "characteristic"),
    ("Upper Limit", None), ("Lower Limit", None), ("Upper Spec", None), ("Lower Spec", None),
    ("Upper Spec Limit", None), ("Upper Tolerance Limit", None), ("Lower Tolerance Limit", None),
    ("Upper Tol Limit", None), ("Lower Tol Limit", None), ("Tol Max/Min", None),
    ("Lower Control Limit", None), ("Upper Control Limit", None),
    ("UCL", None), ("LCL", None), ("UTL", None), ("LTL", None), ("Tolerance Class", None),
    ("Tol Class", None), ("Tolerance Zone", None), ("Tolerance Band", None), ("Tolerance Grade", None),
    ("Tol Max", None), ("Tol Min", None), ("Max Tol", None), ("Upper", None), ("Lower", None),
    ("Upper Tolerances", None), ("Üst Tolerans Limiti", None), ("Tolerans Sınıfı", None),
    ("(mm)", None), ("(N-m)", None), ("( )", None), ("+", None), ("-", None), ("(+)", None),
    ("", None), ("1", None), ("-1", None),
]

#: Tolerance rows above with no direction word: a unit bracket must not change them.
_UNIT_SUFFIXES = (" (mm)", " [N-m]", " (lbf-in)", " (10^-3 mm)", " [N - m]")


@pytest.mark.parametrize("header,key", TOLERANCE_HEADERS)
def test_tolerance_header_mapping(header, key):
    assert study_loader._map_header(header) == key


@pytest.mark.parametrize("suffix", _UNIT_SUFFIXES)
def test_tolerance_header_mapping_ignores_a_unit_bracket(suffix):
    """Property check: appending a unit leaves every tolerance row of the table where it was."""
    rows = [(h, k) for h, k in TOLERANCE_HEADERS if k in ("tol", "tol_plus", "tol_minus")]
    assert len(rows) >= 200
    moved = [(h, k, study_loader._map_header(h + suffix)) for h, k in rows
             if study_loader._map_header(h + suffix) != k]
    assert moved == []


class TestHyphenInToleranceHeaders:
    DATA = _csv("D\n" + "".join(f"{v}\n".replace(".", ",") for v in _wave(40, 10.0, 0.01)))

    def _limits(self, header_row: str, values_row: str):
        study = load_study(
            self.DATA, "d.csv",
            specs_data=_csv(f"characteristic;nominal;{header_row};n\nD;10;{values_row};1\n"),
            specs_filename="s.csv",
        )
        assert study.ok, study.error
        study = _without_unit_notes(study)
        return study, (study.specs[0].lsl, study.specs[0].usl)

    def test_hyphenated_upper_tolerance_is_the_upper_side(self):
        study, limits = self._limits("Üst-Tolerans;Alt Tolerans", "0,08;0,2")
        assert limits == pytest.approx((9.8, 10.08))
        assert study.warnings == ()
        study, limits = self._limits("Tol-Plus;Tol-Minus", "0,08;0,2")
        assert limits == pytest.approx((9.8, 10.08))

    def test_unit_hyphen_does_not_make_a_symmetric_tolerance_one_sided(self):
        for header in ("Tolerance (N-m)", "Tolerance (lbf-in)"):
            study, limits = self._limits(header, "0,2")
            assert limits == pytest.approx((9.8, 10.2)), header
            assert study.warnings == ()


class TestExcelDeclaredDimension:
    """Decision 14: the declared <dimension> is not trusted."""

    @staticmethod
    def _with_dimension(blob: bytes, ref: str, sheet_file: str = "xl/worksheets/sheet1.xml") -> bytes:
        import re
        import zipfile

        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                content = src.read(info.filename)
                if info.filename == sheet_file:
                    text = content.decode("utf-8")
                    patched = re.sub(r'<dimension ref="[^"]*"\s*/>', f'<dimension ref="{ref}"/>', text)
                    assert patched != text or f'ref="{ref}"' in text
                    content = patched.encode("utf-8")
                dst.writestr(info, content)
        return out.getvalue()

    def _workbook(self) -> bytes:
        rows = [["A", "B", "C"]] + [[i, _readings(3, 10.0, 0.05, 40)[i], 5.0 + i] for i in range(40)]
        specs = [["characteristic", "usl"], ["B", 11], ["C", 100]]
        return _xlsx({"Data": rows, "Specs": specs})

    def test_declared_dimension_smaller_than_the_data_is_ignored(self):
        for ref in ("A1:B21", "A1", "A1:C41"):
            blob = self._with_dimension(self._workbook(), ref)
            study = load_study(blob, "d.xlsx")
            assert study.ok, (ref, study.error)
            assert study.frame.shape == (40, 3), ref
            assert study.frame["C"].tolist()[-1] == 44.0, ref
            result = _single(study, "B")
            assert len(result.request.values) == 40, ref

    def test_declared_dimension_on_the_specification_sheet(self):
        blob = self._with_dimension(self._workbook(), "A1", "xl/worksheets/sheet2.xml")
        study = load_study(blob, "d.xlsx")
        assert study.ok and [s.name for s in study.specs] == ["B", "C"]

    def test_sparse_sheet_is_still_refused_before_padding(self, monkeypatch):
        import tracemalloc

        book = Workbook()
        sheet = book.active
        sheet.title = "Data"
        sheet["A1"] = "x"
        sheet.cell(row=12_000, column=1_000, value=1)
        buffer = io.BytesIO()
        book.save(buffer)
        monkeypatch.setattr(study_loader, "MAX_CELLS", 200_000)
        tracemalloc.start()
        study = load_study(buffer.getvalue(), "s.xlsx", specs_data=_csv("characteristic\nx\n"),
                           specs_filename="s.csv")
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert not study.ok and "too large" in study.error and "200000" in study.error
        assert peak < 40 * 1024 * 1024, peak


class TestCommaSpecificationFile:
    """Decision 15."""

    def test_quoted_thousands_style_limit_in_a_comma_csv_is_a_row_error(self):
        data = _csv("Torque\n" + "".join(f"{v}\n" for v in range(996, 1006)))
        spec = _csv('characteristic,lsl,usl\nTorque,"1,000",1010\nOther,990,"1,010"\nFine,990,1010\n')
        study = load_study(data, "t.csv", specs_data=spec, specs_filename="s.csv")
        assert study.ok, study.error
        torque, other, fine = study.specs
        assert torque.error and "lsl '1,000'" in torque.error and "decimal point" in torque.error
        assert other.error and "usl '1,010'" in other.error
        assert fine.error is None and (fine.lsl, fine.usl) == (990.0, 1010.0)
        assert torque.error in study.warnings
        assert _single(study, "Torque").status is StudyStatus.FAILED

    def test_semicolon_and_excel_specification_files_still_read_a_decimal_comma(self):
        data = _csv("Torque\n1\n2\n")
        study = load_study(data, "t.csv", specs_data=_csv("characteristic;lsl;usl\nTorque;9,5;10,5\n"),
                           specs_filename="s.csv")
        assert (study.specs[0].lsl, study.specs[0].usl) == (9.5, 10.5)
        book = _xlsx({"Data": [["T"], [1]], "Specs": [["characteristic", "lsl"], ["T", "9,5"]]})
        assert load_study(book, "d.xlsx").specs[0].lsl == 9.5


class TestSignedTwoColumnWarning:
    """Decision 16."""

    def test_signed_decimal_commas_split_into_two_columns_warn(self):
        text = "Sapma,mm\n-1,5\n2,3\n-0,7\n1,0\n0,4\n-2,0\n+1,1\n−0,3\n"
        study = load_study(
            _csv(text), "k.csv", specs_data=_csv("characteristic;lsl;usl\nSapma;-5;5\n"),
            specs_filename="s.csv",
        )
        assert study.ok
        assert list(study.frame.columns) == ["Sapma", "mm"]
        warning = next(w for w in study.warnings if "two columns" in w)
        assert "'Sapma'" in warning and "'mm'" in warning

    def test_no_warning_when_a_decimal_point_is_present(self):
        study = load_study(
            _csv("a,b\n-1.5,2\n"), "k.csv", specs_data=_csv("characteristic;usl\na;5\n"),
            specs_filename="s.csv",
        )
        assert not any("two columns" in w for w in study.warnings)


class TestSingleColumnDotContradiction:
    """Decision 17."""

    def test_998_next_to_1_002_in_a_single_column_warns(self):
        study = load_study(
            _csv("T\n998\n1.002\n999\n1.005\n"), "t.csv",
            specs_data=_csv("characteristic;lsl;usl\nT;990;1010\n"), specs_filename="s.csv",
        )
        assert study.frame["T"].tolist() == [998.0, 1.002, 999.0, 1.005]
        warnings = [w for w in study.warnings if "Column 'T'" in w and "point" in w]
        assert len(warnings) == 1 and "2 cell(s)" in warnings[0]

    def test_single_column_of_three_decimals_stays_quiet(self):
        study = load_study(
            _csv("T\n9.980\n9.982\n9.975\n"), "t.csv",
            specs_data=_csv("characteristic;lsl;usl\nT;9;11\n"), specs_filename="s.csv",
        )
        assert study.warnings == ()

    def test_comma_separated_file_with_a_point_is_not_checked(self):
        study = load_study(
            _csv("T,U\n998,1\n1.002,2\n"), "t.csv",
            specs_data=_csv("characteristic;usl\nT;5\n"), specs_filename="s.csv",
        )
        assert not any("Column 'T'" in w for w in study.warnings)


class TestScaleWarning:
    """Decision 18."""

    @staticmethod
    def _load(data: str, spec: str, data_name="d.csv"):
        return load_study(_csv(data), data_name, specs_data=_csv(spec), specs_filename="s.csv")

    @staticmethod
    def _scale(study):
        return [w for w in study.warnings if "median" in w]

    def test_thousands_read_as_decimals_is_flagged(self):
        # a Turkish export: 1.234 means 1234, the limits say 1200..1270
        data = "Boy;Öteki\n" + "".join(f"1.{230 + i};1\n" for i in range(8))
        study = self._load(data, "characteristic;lsl;usl\nBoy;1200;1270\n")
        assert study.ok
        warnings = self._scale(study)
        assert len(warnings) == 1
        assert "'Boy'" in warnings[0] and "1200" in warnings[0] and "1270" in warnings[0]
        assert "1.23" in warnings[0] and "thousands" in warnings[0] and "unit" in warnings[0]
        assert study.frame["Boy"].tolist()[0] == 1.23                      # values untouched

    def test_flag_in_the_other_direction_and_for_excel(self):
        data = "Boy\n" + "".join(f"{1234 + i}\n" for i in range(5))
        study = self._load(data, "characteristic;lsl;usl\nBoy;1,2;1,27\n")
        assert len(self._scale(study)) == 1
        book = _xlsx({"Data": [["Boy"]] + [[f"1,{234 + i}"] for i in range(5)],
                      "Specs": [["characteristic", "lsl", "usl"], ["Boy", 1200, 1270]]})
        assert len(self._scale(load_study(book, "d.xlsx"))) == 1

    def test_one_sided_limit_far_in_the_violating_direction_is_flagged(self):
        data = "T\n" + "".join(f"{5000 + i}\n" for i in range(5))
        assert len(self._scale(self._load(data, "characteristic;usl\nT;10\n"))) == 1
        data = "T\n" + "".join(f"0.{i + 1}\n" for i in range(5))
        assert len(self._scale(self._load(data, "characteristic;lsl\nT;500\n"))) == 1

    def test_legitimate_data_gives_no_scale_warning(self):
        cases = [
            # two-sided, data around the nominal
            ("D\n" + "".join(f"{v}\n" for v in _wave(20, 9.9, 0.02)), "characteristic;lsl;usl\nD;9,8;10,2\n"),
            # one-sided USL: data far below the limit is normal (flatness, runout)
            ("D\n0.002\n0.003\n0.004\n", "characteristic;usl\nD;10\n"),
            # one-sided LSL: data far above is normal
            ("D\n4000\n4100\n4200\n", "characteristic;lsl\nD;5\n"),
            # signed deviations around zero
            ("D\n-0.2\n0.1\n-0.4\n0.3\n", "characteristic;lsl;usl\nD;-0,5;0,5\n"),
            # nominal at zero, tiny readings
            ("D\n0.001\n-0.002\n0.003\n", "characteristic;nominal;tol\nD;0;0,05\n"),
            # a limit of zero
            ("D\n5\n6\n7\n", "characteristic;lsl;usl\nD;0;10\n"),
        ]
        for data, spec in cases:
            study = self._load(data, spec)
            assert study.ok, (data, study.error)
            assert self._scale(study) == [], (data, study.warnings)

    def test_unmatched_columns_stay_silent(self):
        data = "Boy;Other\n1.234;7\n1.240;8\n"
        study = self._load(data, "characteristic;lsl;usl\nNope;1200;1270\n")
        assert self._scale(study) == []
        # a spec row with an error is not checked either
        study = self._load(data, "characteristic;lsl;usl\nBoy;abc;1270\n")
        assert self._scale(study) == []
        # a column that appears twice cannot be matched
        study = self._load("Boy;Boy\n1.234;1.2\n1.240;1.3\n", "characteristic;lsl;usl\nBoy;1200;1270\n")
        assert self._scale(study) == []

    def test_text_cells_and_blanks_are_ignored_in_the_median(self):
        data = "D\nabc\n\n9,9\n10,0\n10,1\n"
        study = self._load(data, "characteristic;lsl;usl\nD;9,5;10,5\n")
        assert self._scale(study) == []


# ---------------------------------------------------------------------------
# Review round 3
# ---------------------------------------------------------------------------
class TestOrdinaryThreeDecimalsStayQuiet:
    """Decision 19: only a leading group of 1-9 can be a thousands group."""

    SPEC = "characteristic;lsl;usl\nD;-1;1\n"

    def _warnings(self, data: bytes, name: str = "d.csv"):
        study = load_study(data, name, specs_data=_csv(self.SPEC), specs_filename="s.csv")
        assert study.ok, study.error
        return study

    def test_single_column_csv_with_point_decimals(self):
        text = "D\n0.012\n0.000\n-0.004\n0.008\n-0.011\n0.003\n0.000\n0.006\n"
        study = self._warnings(_csv(text))
        assert study.warnings == ()
        assert study.frame["D"].tolist()[:3] == [0.012, 0.0, -0.004]

    def test_semicolon_csv_with_comma_and_point_decimals(self):
        for text in ("D;U\n0,125;1\n0,000;2\n-0,004;3\n", "D;U\n0.125;1\n0.000;2\n-0.004;3\n"):
            assert self._warnings(_csv(text)).warnings == (), text
        text = "D\n0,125\n0,000\n-0,004\n0,250\n"           # single column with decimal commas
        assert self._warnings(_csv(text)).warnings == ()

    def test_excel_text_cells(self):
        book = _xlsx({"Data": [["D"], ["0,125"], ["0,000"], ["0.012"], ["-0,004"]],
                      "Specs": [["characteristic", "lsl", "usl"], ["D", -1, 1]]})
        assert load_study(book, "d.xlsx").warnings == ()

    def test_real_contradictions_still_warn(self):
        single = self._warnings(_csv("D\n998\n1.002\n999\n1.005\n"))
        assert any("Column 'D'" in w and "point" in w for w in single.warnings)
        semicolon = self._warnings(_csv("D;U\n998;1\n1,002;2\n999;3\n1,005;4\n"))
        assert any("Column 'D'" in w and "comma" in w for w in semicolon.warnings)
        zero_in_column = self._warnings(_csv("D\n0.000\n998\n1.002\n999\n"))
        assert any("Column 'D'" in w and "point" in w for w in zero_in_column.warnings)


class TestEnglishToleranceSides:
    def test_upper_and_lower_tolerance_end_to_end(self):
        data = _csv("D\n" + "".join(f"{v}\n" for v in _wave(40, 10.0, 0.01)))
        for upper, lower in (("Upper Tolerance", "Lower Tolerance"), ("Upper Tol", "Lower Tol"),
                             ("Tol Upper", "Tol Lower")):
            study = load_study(
                data, "d.csv",
                specs_data=_csv(f"characteristic;nominal;{upper};{lower};n\nD;10;0,08;0,2;1\n"),
                specs_filename="s.csv",
            )
            assert study.ok and study.warnings == (), (upper, study.warnings)
            assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.08)), upper


class TestScaleWarningSigns:
    """Decision 22: a limit of the other sign gives no scale diagnosis."""

    @staticmethod
    def _scale(data: str, spec: str):
        study = load_study(_csv(data), "d.csv", specs_data=_csv(spec), specs_filename="s.csv")
        assert study.ok, study.error
        return [w for w in study.warnings if "median" in w]

    def test_limit_and_median_of_different_sign_stay_silent(self):
        data = "D\n" + "".join(f"-0.{150 + i}\n" for i in range(5))
        assert self._scale(data, "characteristic;lsl;usl\nD;0,001;0,5\n") == []
        data = "D\n" + "".join(f"0.{200 + i}\n" for i in range(5))
        assert self._scale(data, "characteristic;lsl;usl\nD;-0,02;-0,001\n") == []

    def test_same_sign_far_values_still_warn(self):
        data = "D\n" + "".join(f"-{5000 + i}\n" for i in range(5))
        assert len(self._scale(data, "characteristic;lsl;usl\nD;-10;-5\n")) == 1


class TestCommaSpecificationMessage:
    """Decision 23: the message does not guess why."""

    def test_message_names_the_comma_and_the_remedy_for_every_such_cell(self):
        data = _csv("T\n1\n2\n")
        spec = _csv('characteristic,lsl,usl,nominal,n\nA,"9,5",10,,\nB,9,10,"9,8",\nC,9,10,,"5,0"\n')
        study = load_study(data, "t.csv", specs_data=spec, specs_filename="s.csv")
        a, b, c = study.specs
        for spec_row, cell in ((a, "9,5"), (b, "9,8"), (c, "5,0")):
            assert spec_row.error and f"'{cell}'" in spec_row.error, spec_row.error
            assert "comma" in spec_row.error and "decimal point" in spec_row.error
            assert "';'" in spec_row.error
        assert "cannot be told" in a.error                     # it says it is not known which one
        assert "whole number" not in c.error                   # the subgroup cell gets the same message


# ---------------------------------------------------------------------------
# Review round 4
# ---------------------------------------------------------------------------
class TestToleranceHeaderRuleEndToEnd:
    """Decisions 25 and 26 through load_study (nominal 10, tolerance 0,2)."""

    DATA = _csv("D\n" + "".join(f"{v}\n".replace(".", ",") for v in _wave(40, 10.0, 0.01)))

    def _study(self, headers: str, values: str):
        study = load_study(
            self.DATA, "d.csv",
            specs_data=_csv(f"characteristic;nominal;{headers};n\nD;10;{values};1\n"),
            specs_filename="s.csv",
        )
        assert study.ok, study.error
        return _without_unit_notes(study)

    def test_one_sided_and_symmetric_headers(self):
        cases = [
            ("Tol (-ve)", "0,2", (9.8, None)),
            ("Tol (+ve)", "0,2", (None, 10.2)),
            ("Tolerance (N - m)", "0,2", (9.8, 10.2)),
            ("Tol (- mm)", "0,2", (9.8, None)),
            ("Tol (+, mm)", "0,2", (None, 10.2)),
            ("Tol (alt)", "0,2", (9.8, None)),
            ("Tolerance (Upper)", "0,2", (None, 10.2)),
            ("Üst-Tolerans;Alt Tolerans", "0,08;0,2", (9.8, 10.08)),
            ("Tol (+, mm);Tol (-, mm)", "0,1;0,2", (9.8, 10.1)),
            ("Tolerance Upper;Tolerance Lower", "0,08;0,2", (9.8, 10.08)),
        ]
        for headers, values, limits in cases:
            study = self._study(headers, values)
            spec = study.specs[0]
            assert spec.error is None, (headers, spec.error)
            assert (spec.lsl, spec.usl) == pytest.approx(limits), headers
            assert study.warnings == (), (headers, study.warnings)

    def test_direction_word_against_the_sign_wins_with_a_warning(self):
        study = self._study("Üst Tol (-)", "0,2")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((None, 10.2))
        (warning,) = study.warnings
        assert "Column 'Üst Tol (-)'" in warning and "tol_plus" in warning and "minus" in warning
        study = self._study("Lower Tol (+)", "0,2")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, None))
        (warning,) = study.warnings
        assert "Column 'Lower Tol (+)'" in warning and "tol_minus" in warning and "plus" in warning

    def test_agreeing_or_absent_signs_give_no_warning(self):
        for header in ("Üst Tol (+)", "Alt Tol (-)", "Upper Tol", "Tol (alt)", "Lower Tol –"):
            assert self._study(header, "0,2").warnings == (), header

    def test_classify_reports_the_conflict(self):
        assert study_loader._classify_header("Üst Tol (-)")[:2] == ("tol_plus", True)
        assert study_loader._classify_header("Üst Tol (+/-)")[:2] == ("tol_plus", True)
        assert study_loader._classify_header("Üst Tol (+)")[:2] == ("tol_plus", False)
        assert study_loader._classify_header("Tol (-)")[:2] == ("tol_minus", False)
        assert study_loader._classify_header("LSL (-)")[:2] == ("lsl", False)


class TestScaleWarningSignWithoutProduct:
    """Decision 27: the sign comparison does not multiply (no underflow)."""

    def test_tiny_same_sign_values_are_compared_by_sign(self):
        assert study_loader._beyond(1e-300, 1e-200, upper=False) is True
        assert study_loader._beyond(-1e-300, -1e-200, upper=True) is True
        assert study_loader._beyond(-1e-300, 1e-200, upper=False) is False
        assert study_loader._beyond(0.0, -5.0, upper=True) is False
        assert study_loader._beyond(0.0, 5.0, upper=False) is False

    def test_end_to_end(self):
        data = _csv("D\n1e-300\n1e-300\n1e-300\n")
        study = load_study(data, "d.csv", specs_data=_csv("characteristic;lsl;usl\nD;1e-200;1\n"),
                           specs_filename="s.csv")
        assert study.ok, study.error
        assert len([w for w in study.warnings if "median" in w]) == 1


# ---------------------------------------------------------------------------
# Review round 5
# ---------------------------------------------------------------------------
class TestRoundFiveEndToEnd:
    """Decisions 28, 29 and 32 through load_study (nominal 10)."""

    DATA = _csv("D\n" + "".join(f"{v}\n".replace(".", ",") for v in _wave(40, 10.0, 0.01)))

    def _study(self, headers: str, values: str):
        study = load_study(
            self.DATA, "d.csv",
            specs_data=_csv(f"characteristic;nominal;{headers};n\nD;10;{values};1\n"),
            specs_filename="s.csv",
        )
        assert study.ok, study.error
        return _without_unit_notes(study)

    def test_limit_like_tolerance_headers_give_no_limits(self):
        for headers, values in (
            ("Tol (min)", "-0,1"), ("Tol (max)", "0,3"), ("Tol (max);Tol (min)", "0,3;-0,1"),
            ("Tol (maks)", "0,3"), ("Tolerance (Upper Limit);Tolerance (Lower Limit)", "10,2;9,8"),
            ("Tolerans (üst sınır)", "10,2"), ("Tol (total)", "0,4"), ("Tol (toplam)", "0,4"),
            ("Tol (range)", "0,4"), ("Tol Max;Tol Min", "0,3;-0,1"),
        ):
            study = self._study(headers, values)
            spec = study.specs[0]
            assert (spec.lsl, spec.usl) == (None, None), headers
            for header in headers.split(";"):
                assert any(f"Column '{header}'" in w and "not recognised" in w for w in study.warnings), (
                    header, study.warnings)

    def test_dash_before_the_unit_warns_when_no_upper_column(self):
        study = self._study("Tolerance – (mm)", "0,2")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, None))
        (warning,) = study.warnings
        assert "Column 'Tolerance – (mm)'" in warning and "tol_minus" in warning
        assert "Tolerance (mm)" in warning                    # says how to write it if symmetric

    def test_dash_before_the_unit_with_an_upper_column_is_quiet(self):
        study = self._study("Tolerance – (mm);Tolerance + (mm)", "0,2;0,1")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.1))
        assert study.warnings == ()

    def test_dash_before_the_unit_after_a_side_word_is_not_a_sign(self):
        study = self._study("Upper Tol – (mm);Lower Tol – (mm)", "0,1;0,2")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.1))
        assert study.warnings == ()
        assert study_loader._classify_header("Upper Tol – (mm)")[:2] == ("tol_plus", False)

    def test_symmetric_and_sided_tolerance_in_one_row_warn(self):
        study = self._study("Tol;Upper Tol", "0,2;0,1")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.1))
        (warning,) = study.warnings
        assert "Row 2" in warning and "tol_plus" in warning and "tol" in warning
        assert "USL" in warning and "LSL" in warning
        # a row that fills only one of them is quiet
        assert self._study("Tol;Upper Tol", "0,2;").warnings == ()
        assert self._study("Tol;Upper Tol", ";0,1").warnings == ()


class TestLongHeaders:
    """Decision 30: a header over 256 characters is not mapped, and costs no regex time."""

    LONG = {
        "nested brackets 40 KB": "Tol " + "(" * 20_000 + ")" * 20_000,
        "300 000 dashes": "Tol " + "-" * 300_000,
        "30 KB of spaces": "Tol" + " " * 30_000 + "x",
        "300-letter unit": "Tol (" + "m" * 300 + ")",
        "257 letters": "L" * 257,
    }

    def test_long_headers_are_not_mapped(self):
        for label, header in self.LONG.items():
            assert study_loader._map_header(header) is None, label
        assert study_loader._map_header("Tolerance" + " " * 240 + "(mm)") == "tol"   # 253 characters

    def test_long_headers_load_quickly_with_a_warning(self):
        import time

        started = time.perf_counter()
        assert study_loader._map_header(self.LONG["300 000 dashes"]) is None
        assert time.perf_counter() - started < 2.0
        data = _csv("D\n10\n10,1\n9,9\n")
        # the csv module refuses a field over 131 072 characters, so 100 000 dashes end to end
        cases = dict(self.LONG, **{"300 000 dashes": "Tol " + "-" * 100_000})
        for label, header in list(cases.items())[:3]:
            spec = ("characteristic;nominal;" + header + "\nD;10;0,2\n").encode("utf-8")
            started = time.perf_counter()
            study = load_study(data, "d.csv", specs_data=spec, specs_filename="s.csv")
            elapsed = time.perf_counter() - started
            assert study.ok, (label, study.error)
            assert elapsed < 2.0, (label, elapsed)
            assert any("longer than 256 characters" in w for w in study.warnings), label
            assert (study.specs[0].lsl, study.specs[0].usl) == (None, None), label


class TestClosingPatchEndToEnd:
    """Dotted names, long unsure words, units with min and one-sided headers through load_study."""

    DATA = _csv("D\n" + "".join(f"{v}\n".replace(".", ",") for v in _wave(40, 10.0, 0.01)))

    def _study(self, headers: str, values: str):
        study = load_study(
            self.DATA, "d.csv",
            specs_data=_csv(f"characteristic;nominal;{headers};n\nD;10;{values};1\n"),
            specs_filename="s.csv",
        )
        assert study.ok, study.error
        return _without_unit_notes(study)

    def test_dotted_name_before_the_dash_warns_like_the_undotted_one(self):
        for header, fix in (("Tol. – (mm)", "Tol. (mm)"), ("Tol. – [µm]", "Tol. [µm]"),
                            ("Tol. - (mm)", "Tol. (mm)"), ("Tolerans. - (mm)", "Tolerans. (mm)"),
                            ("Tol – (mm)", "Tol (mm)")):
            if "µm" in header:   # decision F2a: a µm tolerance needs the unit of the characteristic
                study = self._study(header + ";unit", "0,2;µm")
            else:
                study = self._study(header, "0,2")
            assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, None)), header
            (warning,) = study.warnings
            assert f"Column '{header}'" in warning and "tol_minus" in warning, warning
            assert fix in warning, warning

    def test_dotted_name_with_an_upper_column_or_a_side_word_is_quiet(self):
        study = self._study("Tol. – (mm);Tol. + (mm)", "0,2;0,1")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.1))
        assert study.warnings == ()
        study = self._study("Üst Tol. – (mm);Alt Tol. – (mm)", "0,1;0,2")
        assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.1))
        assert study.warnings == ()

    def test_unsure_headers_give_no_limits_and_a_warning(self):
        for headers, values in (
            ("Tolerance (Minimum)", "-0,1"), ("Tolerance (Maximum)", "0,3"),
            ("Tolerans (maksimum)", "0,3"), ("Tolerance (Upper Limits);Tolerance (Lower Limits)", "10,2;9,8"),
            ("Tolerans (sınırlar)", "0,4"), ("Tolerans (aralığı)", "0,4"), ("Tolerans (aralık)", "0,4"),
            ("Tol (unilateral)", "0,2"), ("Tolerance (one-sided)", "0,2"), ("Tolerans (tek taraflı)", "0,2"),
            ("Tolerans (tek yönlü)", "0,2"), ("Tol (+0/-0.2)", "0,2"), ("Tol (+0.1/-0.2)", "0,2"),
            ("Tol (min)", "-0,1"), ("Tol Min", "-0,1"), ("Tol (min.)", "-0,1"),
        ):
            study = self._study(headers, values)
            assert (study.specs[0].lsl, study.specs[0].usl) == (None, None), headers
            for header in headers.split(";"):
                assert any(f"Column '{header}'" in w and "not recognised" in w for w in study.warnings), (
                    header, study.warnings)

    def test_min_inside_a_unit_is_a_symmetric_tolerance_again(self):
        for header in ("Tol (1/min)", "Tol (m/min)", "Tol (l/min)", "Tol (min-1)", "Tolerance (N·min)"):
            study = self._study(header, "0,2")
            assert (study.specs[0].lsl, study.specs[0].usl) == pytest.approx((9.8, 10.2)), header
            assert study.warnings == (), (header, study.warnings)
