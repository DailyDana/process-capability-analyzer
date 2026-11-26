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

    def test_quoted_decimal_comma_in_a_comma_csv(self):
        frame = read_table(_csv('a,b\n"1,5",2\n"2,5",3\n'), "d.csv")
        assert frame["a"].tolist() == [1.5, 2.5]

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
        # empty text lines vanish; rows made of separators are blank rows (the last one is trailing)
        assert len(frame) == 3
        column = frame["a"].tolist()
        assert column[0] == 1.0 and np.isnan(column[1]) and column[2] == 4.0
        assert frame["b"].tolist()[:2] == [2.0, 3.0] and np.isnan(frame["b"].tolist()[2])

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
