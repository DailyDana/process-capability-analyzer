"""Command line: ``spc-analyzer study`` (Task 5).

``main([...])`` is called directly (no subprocess) on real files written to
``tmp_path``; the PDF is read back with pypdf and the CSV summary with the
``csv`` module. The security checks write real files and read them back:
output paths, formula injection in the CSV, untrusted text on the console.
"""

from __future__ import annotations

import csv
import io
import re
import runpy
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest
from openpyxl import Workbook
from pypdf import PdfReader

from app import cli
from app.cli import (
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_USAGE,
    MAX_CONSOLE_WARNINGS,
    build_parser,
    csv_cell,
    default_report_path,
    main,
)
from app.reporting.study_pdf import SUMMARY_KEYS, summary_rows
from app.services.study import StudyOptions, run_study
from app.services.study_loader import load_study
from app.spc.rules import RuleSet

N = 40


def _values(seed: int, mean: float, sd: float, n: int = N) -> list[float]:
    return [round(float(v), 4) for v in np.random.RandomState(seed).normal(mean, sd, n)]


DATA = {"Çap ığşİ": _values(1, 10.0, 0.3), "Boy": _values(2, 50.0, 0.5)}
SPEC_ROWS = [["Çap ığşİ", 9.0, 11.0, "mm"], ["Boy", 49.0, 51.0, "mm"]]


def _workbook(path: Path, data: dict, spec_rows: list, *, spec_header=None, specs_sheet="Specs"):
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    names = list(data)
    ws.append(names)
    for i in range(max(len(v) for v in data.values())):
        ws.append([data[c][i] if i < len(data[c]) else None for c in names])
    if specs_sheet is not None:
        sp = wb.create_sheet(specs_sheet)
        sp.append(spec_header or ["characteristic", "lsl", "usl", "unit"])
        for row in spec_rows:
            sp.append(row)
    wb.save(path)
    return path


def _csv_files(folder: Path, data: dict, spec_rows: list, spec_header=None) -> tuple[Path, Path]:
    """Data and specification as ';'-separated CSV (cells may hold any character)."""
    names = list(data)
    lines = [";".join(names)]
    for i in range(max(len(v) for v in data.values())):
        lines.append(";".join(str(data[c][i]) if i < len(data[c]) else "" for c in names))
    data_path = folder / "data.csv"
    data_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    header = spec_header or ["characteristic", "lsl", "usl", "unit"]
    spec_lines = [";".join(header)] + [";".join(str(c) for c in row) for row in spec_rows]
    specs_path = folder / "specs.csv"
    specs_path.write_text("\n".join(spec_lines) + "\n", encoding="utf-8")
    return data_path, specs_path


def _run(capsys, argv) -> tuple[int, str, str]:
    code = main([str(a) for a in argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _pdf_text(path: Path) -> str:
    return " ".join(page.extract_text() for page in PdfReader(str(path)).pages)


def _read_csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM expected (Excel)"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


def _no_traceback(err: str) -> None:
    assert "Traceback" not in err
    assert "UserWarning" not in err


# ---------------------------------------------------------------------------
# A successful run (built once, checked by several tests)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def success(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ok")
    book = _workbook(folder / "olcumler.xlsx", DATA, SPEC_ROWS,
                     spec_header=["characteristic", "lsl", "usl", "unit", "Weird header"])
    out, err = io.StringIO(), io.StringIO()
    real = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        code = main(["study", str(book), "--summary", str(folder / "summary.csv"),
                     "--title", "Bracket <b>study</b>", "--part-id", "P-1"])
    finally:
        sys.stdout, sys.stderr = real
    return {"folder": folder, "book": book, "code": code, "out": out.getvalue(),
            "err": err.getvalue()}


class TestSuccess:
    def test_exit_code_and_default_report_next_to_the_data(self, success):
        assert success["code"] == EXIT_OK
        pdf = success["folder"] / "olcumler_study.pdf"
        assert pdf.is_file()
        text = _pdf_text(pdf)
        assert "Boy" in text and "Çap ığşİ" in text
        assert "Bracket <b>study</b>" in text

    def test_console_shows_the_summary_table_and_the_paths(self, success):
        out = success["out"]
        assert "Characteristic" in out and "Cpk" in out and "Status" in out
        assert "Çap ığşİ" in out and "Boy" in out
        assert str((success["folder"] / "olcumler_study.pdf").resolve()) in out
        assert str((success["folder"] / "summary.csv").resolve()) in out
        lines = out.splitlines()
        header = next(i for i, line in enumerate(lines) if line.startswith("#"))
        assert set(lines[header + 1]) <= {"-", " "}

    def test_stderr_has_the_loader_warning_and_one_progress_line(self, success):
        err = success["err"]
        _no_traceback(err)
        assert "warning: Column 'Weird header' in the specification table was not recognised" in err
        assert sum("Analysing 2 characteristics" in line for line in err.splitlines()) == 1

    def test_loader_warnings_are_in_the_pdf(self, success):
        text = _pdf_text(success["folder"] / "olcumler_study.pdf")
        assert "Weird header" in text

    def test_summary_csv(self, success):
        rows = _read_csv(success["folder"] / "summary.csv")
        assert rows[0] == list(SUMMARY_KEYS)
        assert len(rows) == 1 + len(SPEC_ROWS)
        assert {r[1] for r in rows[1:]} == {"Çap ığşİ", "Boy"}

    def test_summary_csv_numbers_are_the_raw_values(self, success):
        book = success["book"]
        loaded = load_study(book.read_bytes(), book.name)
        expected = summary_rows(run_study(loaded.frame, loaded.specs, StudyOptions()))
        rows = _read_csv(success["folder"] / "summary.csv")
        for got, want in zip(rows[1:], expected):
            record = dict(zip(rows[0], got))
            for key in ("cp", "cpk", "pp", "ppk"):
                assert float(record[key]) == want[key]           # full precision
                assert "," not in record[key]                    # decimal point
            assert record["stable"] in ("true", "false")
            assert record["status"] == want["status"]
            assert record["n"] == str(want["n"])


# ---------------------------------------------------------------------------
# Exit codes
# ---------------------------------------------------------------------------
class TestExitCodes:
    def test_one_failed_characteristic_gives_1_and_the_pdf(self, tmp_path, capsys):
        book = _workbook(tmp_path / "p.xlsx", {"Boy": DATA["Boy"]},
                         [SPEC_ROWS[1], ["Missing", 1, 2, "mm"]])
        code, out, err = _run(capsys, ["study", book])
        assert code == EXIT_PARTIAL
        assert (tmp_path / "p_study.pdf").is_file()
        assert "1 of 2 characteristic(s) could not be analysed" in err
        _no_traceback(err)
        assert "Missing" in out

    def test_all_failed_still_writes_the_pdf_with_1(self, tmp_path, capsys):
        book = _workbook(tmp_path / "f.xlsx", {"Boy": DATA["Boy"]},
                         [["Missing", 1, 2, "mm"], ["Gone", 1, 2, "mm"]])
        code, _, err = _run(capsys, ["study", book])
        assert code == EXIT_PARTIAL
        pdf = tmp_path / "f_study.pdf"
        assert pdf.is_file()
        assert "Missing" in _pdf_text(pdf)

    def test_missing_file_gives_2_and_one_line(self, tmp_path, capsys):
        code, out, err = _run(capsys, ["study", tmp_path / "nope.xlsx"])
        assert code == EXIT_USAGE
        assert out == ""
        assert len(err.strip().splitlines()) == 1
        assert "was not found" in err
        _no_traceback(err)

    def test_workbook_without_specs_sheet_gives_2(self, tmp_path, capsys):
        book = _workbook(tmp_path / "n.xlsx", DATA, [], specs_sheet=None)
        code, _, err = _run(capsys, ["study", book])
        assert code == EXIT_USAGE
        assert len(err.strip().splitlines()) == 1
        assert not (tmp_path / "n_study.pdf").exists()

    def test_unreadable_file_gives_2(self, tmp_path, capsys):
        bad = tmp_path / "broken.xlsx"
        bad.write_bytes(b"PK\x03\x04 not really a workbook")
        code, _, err = _run(capsys, ["study", bad])
        assert code == EXIT_USAGE
        assert len(err.strip().splitlines()) == 1
        _no_traceback(err)

    def test_folder_as_data_gives_2(self, tmp_path, capsys):
        code, _, err = _run(capsys, ["study", tmp_path])
        assert code == EXIT_USAGE and "is not a file" in err

    def test_too_large_file_gives_2_before_reading(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "big.xlsx", DATA, SPEC_ROWS)
        monkeypatch.setattr(cli, "MAX_FILE_BYTES", 100)
        code, _, err = _run(capsys, ["study", book])
        assert code == EXIT_USAGE and "larger than" in err

    @pytest.mark.parametrize("argv", [
        ["study"],
        ["study", "x.xlsx", "--rules", "bogus"],
        ["study", "x.xlsx", "--subgroup-size", "0"],
        ["study", "x.xlsx", "--subgroup-size", "abc"],
        ["study", "x.xlsx", "--no-such-option"],
        ["nonsense"],
        [],
    ])
    def test_invalid_arguments_give_2_and_one_line(self, capsys, argv):
        code, out, err = _run(capsys, argv)
        assert code == EXIT_USAGE
        assert out == ""
        assert len(err.strip().splitlines()) == 1
        _no_traceback(err)

    def test_unexpected_error_is_one_line_without_traceback(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "u.xlsx", DATA, SPEC_ROWS)

        def boom(*args, **kwargs):
            raise RuntimeError("engine\nbroke\x1b[2J")

        monkeypatch.setattr(cli, "run_study", boom)
        code, _, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().splitlines() == [
            "error: unexpected RuntimeError: engine ↵ broke[U+001B][2J"]
        assert not (tmp_path / "u_study.pdf").exists()


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
class TestOptions:
    def test_separate_specs_file_with_csv_data(self, tmp_path, capsys):
        data, specs = _csv_files(tmp_path, DATA, SPEC_ROWS)
        out_pdf = tmp_path / "r.pdf"
        code, _, err = _run(capsys, ["study", data, "--specs", specs, "--out", out_pdf])
        assert code == EXIT_OK, err
        assert "Boy" in _pdf_text(out_pdf)

    def test_csv_data_without_specs_gives_2(self, tmp_path, capsys):
        data, _ = _csv_files(tmp_path, DATA, SPEC_ROWS)
        code, _, err = _run(capsys, ["study", data])
        assert code == EXIT_USAGE and len(err.strip().splitlines()) == 1

    def test_unordered_has_pp_ppk_but_no_cp_cpk(self, tmp_path, capsys):
        book = _workbook(tmp_path / "u.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        summary = tmp_path / "s.csv"
        code, _, _ = _run(capsys, ["study", book, "--unordered", "--summary", summary, "--quiet"])
        assert code == EXIT_OK
        rows = _read_csv(summary)
        record = dict(zip(rows[0], rows[1]))
        assert record["cp"] == "" and record["cpk"] == ""
        assert float(record["pp"]) > 0 and float(record["ppk"]) > 0

    def test_quiet_prints_nothing_but_loader_warnings(self, tmp_path, capsys):
        book = _workbook(tmp_path / "q.xlsx", DATA, SPEC_ROWS,
                         spec_header=["characteristic", "lsl", "usl", "unit", "Odd column"])
        code, out, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_OK
        assert out == ""
        assert err.strip().splitlines() == [
            "warning: Column 'Odd column' in the specification table was not recognised "
            "and was ignored."]
        assert "Odd column" in _pdf_text(tmp_path / "q_study.pdf")

    def test_rules_choices_are_every_rule_set(self):
        parser = build_parser()
        for rule in RuleSet:
            assert parser.parse_args(["study", "x.xlsx", "--rules", rule.value]).rules == rule.value
        assert build_parser().parse_args(["study", "x.xlsx"]).rules == StudyOptions().rule_set.value

    def test_rules_reach_the_study(self, tmp_path, capsys, monkeypatch):
        seen = {}
        real = cli.run_study

        def spy(frame, specs, options, **kwargs):
            seen["options"] = options
            return real(frame, specs, options, **kwargs)

        monkeypatch.setattr(cli, "run_study", spy)
        book = _workbook(tmp_path / "r.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        code, _, _ = _run(capsys, ["study", book, "--rules", "western_electric",
                                   "--subgroup-size", "4", "--quiet"])
        assert code == EXIT_OK
        assert seen["options"].rule_set is RuleSet.WECO
        assert seen["options"].subgroup_size == 4
        assert seen["options"].time_ordered is True

    def test_cp1252_console_with_turkish_names(self, tmp_path, monkeypatch):
        book = _workbook(tmp_path / "t.xlsx", {"Çap ığşİ 径": DATA["Boy"]},
                         [["Çap ığşİ 径", 49.0, 51.0, "mm"]])
        out_raw, err_raw = io.BytesIO(), io.BytesIO()
        fake_out = io.TextIOWrapper(out_raw, encoding="cp1252")
        fake_err = io.TextIOWrapper(err_raw, encoding="cp1252")
        monkeypatch.setattr(sys, "stdout", fake_out)
        monkeypatch.setattr(sys, "stderr", fake_err)
        code = main(["study", str(book)])
        fake_out.flush()
        fake_err.flush()
        monkeypatch.undo()
        assert code == EXIT_OK
        text = out_raw.getvalue().decode("cp1252")
        assert "Çap" in text and "?" in text  # ı, ğ, ş, İ replaced, nothing raised

    def test_python_m_app_help(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["app", "--help"])
        with pytest.raises(SystemExit) as exc:
            runpy.run_module("app", run_name="__main__", alter_sys=False)
        assert exc.value.code == EXIT_OK
        assert "study" in capsys.readouterr().out

    def test_study_help_lists_the_options(self, capsys):
        code, out, _ = _run(capsys, ["study", "--help"])
        assert code == EXIT_OK
        for option in ("--specs", "--sheet", "--specs-sheet", "--subgroup-size", "--rules",
                       "--unordered", "--out", "--summary", "--title", "--part-id",
                       "--customer", "--prepared-by", "--calculations", "--quiet"):
            assert option in out
        assert all(rule.value in out for rule in RuleSet)


# ---------------------------------------------------------------------------
# Output paths
# ---------------------------------------------------------------------------
class TestOutputPaths:
    def test_existing_report_is_replaced(self, tmp_path, capsys):
        book = _workbook(tmp_path / "o.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        target = tmp_path / "old.pdf"
        target.write_bytes(b"old content")
        code, _, _ = _run(capsys, ["study", book, "--out", target, "--quiet"])
        assert code == EXIT_OK
        assert target.read_bytes().startswith(b"%PDF")
        assert not list(tmp_path.glob(".spc-*.tmp"))

    def test_write_failure_gives_2_and_leaves_the_old_file(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "o.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        target = tmp_path / "old.pdf"
        target.write_bytes(b"old content")

        def refuse(src, dst):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(cli.os, "replace", refuse)
        code, _, err = _run(capsys, ["study", book, "--out", target, "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().splitlines() == [
            f"error: The report '{target}' could not be written: Permission denied."]
        assert target.read_bytes() == b"old content"
        assert not list(tmp_path.glob(".spc-*.tmp"))

    @pytest.mark.parametrize("which", ["out", "summary"])
    def test_refuses_to_write_over_the_data_file(self, tmp_path, capsys, which):
        book = _workbook(tmp_path / "d.xlsx", DATA, SPEC_ROWS)
        before = book.read_bytes()
        code, _, err = _run(capsys, ["study", book, f"--{which}", book])
        assert code == EXIT_USAGE and "input files" in err
        assert book.read_bytes() == before

    def test_refuses_to_write_over_the_data_file_by_another_spelling(self, tmp_path, capsys,
                                                                     monkeypatch):
        book = _workbook(tmp_path / "d.xlsx", DATA, SPEC_ROWS)
        before = book.read_bytes()
        (tmp_path / "sub").mkdir()
        monkeypatch.chdir(tmp_path / "sub")
        other = "D.XLSX" if sys.platform == "win32" else "d.xlsx"  # Windows: case-insensitive
        code, _, err = _run(capsys, ["study", "../d.xlsx", "--out", f"../../{tmp_path.name}/{other}"])
        assert code == EXIT_USAGE and "input files" in err
        assert book.read_bytes() == before

    def test_refuses_to_write_over_the_specs_file(self, tmp_path, capsys):
        data, specs = _csv_files(tmp_path, DATA, SPEC_ROWS)
        before = specs.read_bytes()
        code, _, err = _run(capsys, ["study", data, "--specs", specs, "--summary", specs])
        assert code == EXIT_USAGE and "input files" in err
        assert specs.read_bytes() == before

    def test_report_and_summary_must_differ(self, tmp_path, capsys):
        book = _workbook(tmp_path / "d.xlsx", DATA, SPEC_ROWS)
        same = tmp_path / "x.pdf"
        code, _, err = _run(capsys, ["study", book, "--out", same, "--summary", same])
        assert code == EXIT_USAGE and "same file" in err
        assert not same.exists()

    def test_missing_output_folder_gives_2_before_any_work(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "d.xlsx", DATA, SPEC_ROWS)
        monkeypatch.setattr(cli, "run_study", lambda *a, **k: pytest.fail("ran the study"))
        code, _, err = _run(capsys, ["study", book, "--out", tmp_path / "no" / "r.pdf"])
        assert code == EXIT_USAGE and "does not exist" in err

    def test_folder_as_output_gives_2(self, tmp_path, capsys):
        book = _workbook(tmp_path / "d.xlsx", DATA, SPEC_ROWS)
        code, _, err = _run(capsys, ["study", book, "--out", tmp_path])
        assert code == EXIT_USAGE and "is a folder" in err

    @pytest.mark.parametrize("name, expected", [
        ("olcumler.xlsx", "olcumler_study.pdf"),
        ("CON.xlsx", "_CON_study.pdf"),
        ("nul.csv", "_nul_study.pdf"),
        ("COM1.data.xlsx", "_COM1.data_study.pdf"),
        ("rapor. .xlsx", "rapor_study.pdf"),
        ("...xlsx", "study_study.pdf"),
        ("a\x1bb\x07.csv", "a_b__study.pdf"),
        ("x\u202egnp.csv", "x_gnp_study.pdf"),
    ])
    def test_default_name(self, tmp_path, name, expected):
        try:
            path = default_report_path(tmp_path / name)
        except (OSError, ValueError):
            pytest.skip("this file system cannot even form the name")
        assert path.name == expected
        assert path.parent == tmp_path.resolve()

    def test_default_name_with_dot_dot_stays_in_the_data_folder(self, tmp_path):
        (tmp_path / "a").mkdir()
        path = default_report_path(tmp_path / "a" / ".." / "data.xlsx")
        assert path == tmp_path.resolve() / "data_study.pdf"

    def test_default_name_is_cut(self, tmp_path):
        path = default_report_path(tmp_path / ("x" * 300 + ".csv"))
        assert path.name == "x" * cli.STEM_LIMIT + "_study.pdf"


# ---------------------------------------------------------------------------
# CSV formula injection
# ---------------------------------------------------------------------------
class TestCsvInjection:
    @pytest.mark.parametrize("text", [
        "=cmd()", "+1", "-1+1", "@SUM(A1)", " =1", chr(0x3000) + "=1",
        "＝SUM(1)", "＋1", "－1", "＠x",
    ])
    def test_formula_like_text_is_prefixed(self, text):
        assert csv_cell(text) == "'" + text

    @pytest.mark.parametrize("text, expected", [
        ("\t=1", "' =1"), ("\r=1", "' =1"), ("\n=1", "' =1"),
        ("a\n=1+9;y", "a =1+9;y"),            # the row is no longer split at the line break
        ("a\r\n@SUM(1)", "a @SUM(1)"),
        ("a\tb" + chr(0x0B) + "c" + chr(0x85) + "d", "a b c d"),
        ("line" + chr(0x2028) + "two", "line two"),
    ])
    def test_line_breaks_and_controls_become_one_blank(self, text, expected):
        assert csv_cell(text) == expected

    @pytest.mark.parametrize("text, expected", [
        ("x;=1+9;y", "x;'=1+9;y"),
        ("x; =1+9", "x; '=1+9"),
        ("x,=1", "x,'=1"),
        ("x;＝1", "x;'＝1"),
        ("x;-1+1", "x;'-1+1"),
        ("x;@SUM(1);y,+2", "x;'@SUM(1);y,'+2"),
        ("x;" + chr(0x200B) + "=1", "x;" + chr(0x200B) + "'=1"),
        (chr(0x200B) + "=1", "'" + chr(0x200B) + "=1"),
        ("a\n=1+9;=2", "a =1+9;'=2"),
    ])
    def test_formula_after_a_list_separator_is_prefixed(self, text, expected):
        # A spreadsheet whose list separator is ';' (Turkish Excel) splits the
        # line there, so a formula character after ';' or ',' starts a new cell.
        assert csv_cell(text) == expected

    @pytest.mark.parametrize("text", ["Boy", "Çap", "", "a=b", "1-2", "X̄–R", "'quoted",
                                      "a;b", "a, b", "Row 3: LSL 1,5"])
    def test_ordinary_text_is_unchanged(self, text):
        assert csv_cell(text) == text

    @pytest.mark.parametrize("value, expected", [
        (-1e20, "-1e+20"), (-1.5e-09, "-1.5e-09"),
        (1.0606048481117964e+20, "1.0606048481117964e+20"),
    ])
    def test_signed_and_exponent_numbers_are_unchanged(self, value, expected):
        assert csv_cell(value) == expected

    def test_separator_variants_round_trip_through_a_real_file(self, tmp_path, capsys):
        names = ["x;=1+9;y", "x; =1+9", "x,=1", "a\n=1+9;y", "a\r\n@SUM(1)", "x;＝1",
                 "x;-1+1", "a;b", "Low"]
        data = {name: _values(30 + i, 10.0, 0.3) for i, name in enumerate(names)}
        data["Low"] = _values(98, 5.0, 0.3)  # negative Cpk/Ppk
        book = _workbook(tmp_path / "sep.xlsx", data,
                         [[name, 9.0, 11.0, "x;=3+4;y" if name == "Low" else "mm"]
                          for name in names])
        summary = tmp_path / "s.csv"
        code, _, err = _run(capsys, ["study", book, "--summary", summary, "--quiet"])
        assert code == EXIT_OK, err
        raw = summary.read_bytes().decode("utf-8-sig")
        assert raw.count("\r\n") == 1 + len(names) and "\n" not in raw.replace("\r\n", "")
        table = _read_csv(summary)
        assert len(table) == 1 + len(names)
        assert all(len(row) == len(SUMMARY_KEYS) for row in table)
        for row in table[1:]:
            for cell in row:
                for piece in re.split(r"[;,]", cell):
                    first = piece.lstrip(" " + chr(0x200B))[:1]
                    assert first not in ("=", "+", "@", "＝", "＋", "－", "＠"), cell
                    if first == "-":
                        float(piece)  # only a number may start with '-' (Cpk, Ppk ...)
        by_name = {dict(zip(table[0], row))["name"]: dict(zip(table[0], row)) for row in table[1:]}
        assert {"x;'=1+9;y", "x; '=1+9", "x,'=1", "a =1+9;y", "a @SUM(1)", "x;'＝1",
                "x;'-1+1", "a;b", "Low"} == set(by_name)
        low = by_name["Low"]
        assert low["unit"] == "x;'=3+4;y"
        assert float(low["cpk"]) < 0 and low["cpk"].startswith("-")
        assert float(low["ppk"]) < 0 and low["ppk"].startswith("-")

    @pytest.mark.parametrize("value, expected", [
        (-0.25, "-0.25"), (1.0 / 3.0, repr(1.0 / 3.0)), (np.float64(-1.5), "-1.5"),
        (float("inf"), "inf"), (float("-inf"), "-inf"), (3, "3"), (np.int64(7), "7"),
        (True, "true"), (False, "false"), (None, ""),
    ])
    def test_values_are_raw(self, value, expected):
        assert csv_cell(value) == expected

    def test_nan_is_written_as_nan(self):
        assert csv_cell(float("nan")) == "nan"

    def test_real_file_round_trip(self, tmp_path, capsys):
        names = ["=cmd()", "-1+1", "@SUM(A1)", "+x", " =1", "＝SUM(1)", "Low"]
        data = {name: _values(10 + i, 10.0, 0.3) for i, name in enumerate(names)}
        data["Low"] = _values(99, 5.0, 0.3)  # far below the LSL: negative Cpk/Ppk
        rows = [[name, 9.0, 11.0, "=unit()" if name == "Low" else "mm"] for name in names]
        data_path, specs_path = _csv_files(tmp_path, data, rows)
        summary = tmp_path / "s.csv"
        code, _, err = _run(capsys, ["study", data_path, "--specs", specs_path,
                                     "--summary", summary, "--quiet",
                                     "--out", tmp_path / "r.pdf"])
        assert code == EXIT_OK, err
        table = _read_csv(summary)
        records = [dict(zip(table[0], row)) for row in table[1:]]
        by_name = {r["name"]: r for r in records}
        for name in names:
            if name == "Low":
                assert name in by_name
                continue
            shown = name.strip() if name.strip() != name else name
            assert "'" + shown in by_name, (name, list(by_name))
        low = by_name["Low"]
        assert low["unit"] == "'=unit()"
        assert float(low["cpk"]) < 0 and not low["cpk"].startswith("'")
        assert float(low["ppk"]) < 0 and not low["ppk"].startswith("'")
        for record in records:
            for key in ("cp", "cpk", "pp", "ppk", "n", "rank"):
                assert not record[key].startswith("'")
                float(record[key])


# ---------------------------------------------------------------------------
# Untrusted text on the console
# ---------------------------------------------------------------------------
class TestConsoleText:
    def test_escape_sequences_and_line_breaks_in_warnings(self, tmp_path, capsys):
        hostile = "\x1b[31mRED\x1b]0:title\x07 \x9b2J line\u2028two\u202e"
        data, specs = _csv_files(tmp_path, {"Boy": DATA["Boy"]}, [SPEC_ROWS[1] + ["x"]],
                                 spec_header=["characteristic", "lsl", "usl", "unit", hostile])
        code, _, err = _run(capsys, ["study", data, "--specs", specs, "--quiet",
                                     "--out", tmp_path / "r.pdf"])
        assert code == EXIT_OK
        assert "\x1b" not in err and "\x9b" not in err and "\x07" not in err
        assert "\u2028" not in err and "\u202e" not in err
        lines = err.strip().splitlines()
        assert len(lines) == 1
        assert "[U+001B][31mRED" in lines[0] and "[U+202E]" in lines[0]

    def test_hostile_file_name_in_an_error(self, tmp_path, capsys):
        code, _, err = _run(capsys, ["study", "missing\x1b[2J\r\nfake.xlsx"])
        assert code == EXIT_USAGE
        assert "\x1b" not in err and "\r" not in err
        assert len(err.strip().splitlines()) == 1

    def test_many_warnings_are_cut_on_the_console_not_in_the_pdf(self, tmp_path, capsys):
        extra = [f"Odd {i}" for i in range(MAX_CONSOLE_WARNINGS + 5)]
        data, specs = _csv_files(tmp_path, {"Boy": DATA["Boy"]},
                                 [SPEC_ROWS[1] + [""] * len(extra)],
                                 spec_header=["characteristic", "lsl", "usl", "unit", *extra])
        pdf = tmp_path / "r.pdf"
        code, _, err = _run(capsys, ["study", data, "--specs", specs, "--quiet", "--out", pdf])
        assert code == EXIT_OK
        lines = err.strip().splitlines()
        assert len(lines) == MAX_CONSOLE_WARNINGS + 1
        assert lines[-1] == "warning: … and 5 more; see the report."
        text = _pdf_text(pdf)
        assert f"Odd {MAX_CONSOLE_WARNINGS + 4}" in text

    def test_missing_glyphs_raise_no_raw_warning(self, tmp_path, capsys):
        name = "径 😀 Ø"
        book = _workbook(tmp_path / "g.xlsx", {name: DATA["Boy"]}, [[name, 49.0, 51.0, "мм😀"]])
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # any warning leaking out of main fails the test
            code, out, err = _run(capsys, ["study", book])
        assert code == EXIT_OK
        _no_traceback(err)
        assert "Warning:" not in err.replace("UserWarning", "")
        assert (tmp_path / "g_study.pdf").is_file()

    def test_console_table_is_aligned_with_combining_marks(self):
        header = ["#", "Chart", "Value"]
        rows = [["1", "X̄–R", "1.000"], ["12", "I–MR", "0.500"]]
        lines = cli.format_table(header, rows)
        assert len(lines) == 4
        assert len({cli._width(line) for line in lines}) == 1


# ---------------------------------------------------------------------------
# Review fixes (T5 fix round 1)
# ---------------------------------------------------------------------------
def _openpyxl_warning_book(src: Path, dst: Path) -> Path:
    """A copy of ``src`` that openpyxl reads with a UserWarning (unsupported extLst)."""
    import zipfile

    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet"):
                data = data.replace(
                    b"</worksheet>",
                    b'<extLst><ext uri="{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}"/></extLst>'
                    b"</worksheet>")
            zout.writestr(item, data)
    return dst


class TestReviewFixes:
    def test_loader_python_warnings_become_one_note(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "w.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        real = cli.load_study

        def noisy(*args, **kwargs):
            warnings.warn("Data Validation extension is not supported\nand will be removed",
                          UserWarning)
            return real(*args, **kwargs)

        monkeypatch.setattr(cli, "load_study", noisy)
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # a warning leaking out of main fails the test
            code, _, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_OK, err
        assert err.strip().splitlines() == [
            "note: UserWarning: Data Validation extension is not supported ↵ and will be removed"]

    def test_real_openpyxl_warning_is_not_printed_raw(self, tmp_path):
        import subprocess

        src = _workbook(tmp_path / "src.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        book = _openpyxl_warning_book(src, tmp_path / "warnbook.xlsx")
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, "-m", "app", "study", str(book), "--quiet"],
            cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=300, env={**__import__("os").environ, "MPLBACKEND": "Agg"},
        )
        assert result.returncode == EXIT_OK, result.stderr
        assert "UserWarning" in result.stderr  # the note names the category ...
        assert "warn(" not in result.stderr and ".py:" not in result.stderr  # ... raw lines do not
        assert all(line.startswith(("note: ", "warning: "))
                   for line in result.stderr.strip().splitlines())

    def test_ctrl_c_is_one_line_and_130(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "c.xlsx", DATA, SPEC_ROWS)

        def interrupt(*args, **kwargs):
            raise KeyboardInterrupt

        monkeypatch.setattr(cli, "run_study", interrupt)
        code, out, err = _run(capsys, ["study", book])
        assert code == 130
        assert err.strip().splitlines()[-1] == "Interrupted."
        _no_traceback(err)
        assert not (tmp_path / "c_study.pdf").exists()

    def test_summary_write_failure_says_the_report_was_written(self, tmp_path, capsys,
                                                                monkeypatch):
        book = _workbook(tmp_path / "s.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        report, summary = tmp_path / "r.pdf", tmp_path / "s.csv"
        real = cli.os.replace
        calls = []

        def second_fails(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise PermissionError(13, "Permission denied")
            return real(src, dst)

        monkeypatch.setattr(cli.os, "replace", second_fails)
        code, _, err = _run(capsys, ["study", book, "--out", report, "--summary", summary,
                                     "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().splitlines() == [
            f"error: The summary '{summary}' could not be written: Permission denied. "
            f"The report was written to '{report.resolve()}'."]
        assert report.read_bytes().startswith(b"%PDF")
        assert not summary.exists()

    def test_quiet_partial_run_still_says_how_many_failed(self, tmp_path, capsys):
        book = _workbook(tmp_path / "p.xlsx", {"Boy": DATA["Boy"]},
                         [SPEC_ROWS[1], ["Missing", 1, 2, "mm"]])
        code, out, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_PARTIAL
        assert out == ""
        assert err.strip().splitlines() == [
            "1 of 2 characteristic(s) could not be analysed; the report lists the reasons."]


# ---------------------------------------------------------------------------
# Review fixes (T5 fix round 2)
# ---------------------------------------------------------------------------
Q = chr(34)  # the double quote, kept out of the literals for readability
SEPARATORS = (";", ",", chr(0xFF1B), chr(0xFF0C), chr(0x061B), chr(0x060C))


def _pieces(cell: str) -> list[str]:
    """``cell`` as a spreadsheet with any list separator may split it, blanks and quotes cut."""
    pieces = [cell]
    for sep in SEPARATORS:
        pieces = [part for piece in pieces for part in piece.split(sep)]
    return [piece.lstrip(" " + Q + chr(0x200B)) for piece in pieces]


class TestQuoteAfterSeparator:
    @pytest.mark.parametrize("text, expected", [
        ("x;" + Q + "=1+9;y", "x;" + Q + "'=1+9;y"),
        ("x;" + Q + "=1+9;", "x;" + Q + "'=1+9;"),
        ("x;" + Q + "+1+9;y", "x;" + Q + "'+1+9;y"),
        ("u;" + Q + "-3+7;v", "u;" + Q + "'-3+7;v"),
        ("x; " + Q + "=1", "x; " + Q + "'=1"),
        ("x;" + Q + Q + "=1", "x;" + Q + Q + "'=1"),
        ("x" + chr(0x061B) + "=1", "x" + chr(0x061B) + "'=1"),
        ("x" + chr(0x060C) + "@A1", "x" + chr(0x060C) + "'@A1"),
        ("x" + chr(0xFF1B) + "=1", "x" + chr(0xFF1B) + "'=1"),
        ("x" + chr(0xFF0C) + "+1", "x" + chr(0xFF0C) + "'+1"),
        (Q + "=1", "'" + Q + "=1"),
    ])
    def test_quote_and_other_separators(self, text, expected):
        assert csv_cell(text) == expected

    @pytest.mark.parametrize("text", ["say " + Q + "hi" + Q, "a;" + Q + "b" + Q, "x" + chr(0x060C) + "y"])
    def test_innocent_quotes_are_unchanged(self, text):
        assert csv_cell(text) == text

    def test_quote_variants_round_trip_through_a_real_cli_run(self, tmp_path, capsys):
        names = ["x;" + Q + "=1+9;y", "x;" + Q + "=1+9;", "x;" + Q + "+1+9;y", "x; " + Q + "=1",
                 "x;" + Q + Q + "=1", "x" + chr(0x061B) + "=1", "x" + chr(0x060C) + "@A1", "Low"]
        data = {name: _values(50 + i, 10.0, 0.3) for i, name in enumerate(names)}
        data["Low"] = _values(97, 5.0, 0.3)
        book = _workbook(tmp_path / "q.xlsx", data,
                         [[name, 9.0, 11.0, "u;" + Q + "-3+7;v" if name == "Low" else "mm"]
                          for name in names])
        summary = tmp_path / "s.csv"
        code, _, err = _run(capsys, ["study", book, "--summary", summary, "--quiet"])
        assert code == EXIT_OK, err
        table = _read_csv(summary)
        assert len(table) == 1 + len(names)
        for row in table[1:]:
            for cell in row:
                for piece in _pieces(cell):
                    first = piece[:1]
                    assert first not in ("=", "+", "@", chr(0xFF1D), chr(0xFF0B), chr(0xFF20)), cell
                    if first in ("-", chr(0xFF0D)):
                        float(piece)  # only a number may start with a minus
        records = [dict(zip(table[0], row)) for row in table[1:]]
        low = next(r for r in records if r["name"] == "Low")
        assert low["unit"] == "u;" + Q + "'-3+7;v"
        assert float(low["cpk"]) < 0 and low["cpk"].startswith("-")
        assert {r["name"] for r in records} == {csv_cell(n) for n in names}


CJK_NAME = "ölçüm " + chr(0x5F84) + " " + chr(0x1F600)


class TestConsolePaths:
    def test_report_and_summary_paths_are_the_real_names(self, tmp_path, capsys):
        book = _workbook(tmp_path / "d.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        report = tmp_path / (CJK_NAME + ".pdf")
        summary = tmp_path / (CJK_NAME + ".csv")
        code, out, _ = _run(capsys, ["study", book, "--out", report, "--summary", summary])
        assert code == EXIT_OK
        assert report.is_file() and summary.is_file()
        assert f"Report:  {report.resolve()}" in out.splitlines()
        assert f"Summary: {summary.resolve()}" in out.splitlines()

    def test_paths_in_errors_are_the_real_names(self, tmp_path, capsys):
        missing = tmp_path / (CJK_NAME + ".xlsx")
        code, _, err = _run(capsys, ["study", missing])
        assert code == EXIT_USAGE
        assert err.strip() == f"error: The data file '{missing}' was not found."

    def test_report_written_message_has_the_real_path(self, tmp_path, capsys, monkeypatch):
        book = _workbook(tmp_path / "s.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        report, summary = tmp_path / (CJK_NAME + ".pdf"), tmp_path / "s.csv"
        real = cli.os.replace
        calls = []

        def second_fails(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise PermissionError(13, "Permission denied")
            return real(src, dst)

        monkeypatch.setattr(cli.os, "replace", second_fails)
        code, _, err = _run(capsys, ["study", book, "--out", report, "--summary", summary,
                                     "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().endswith(f"The report was written to '{report.resolve()}'.")

    @pytest.mark.parametrize("bad", [chr(0x1B) + "[2J", chr(0x9B) + "2J", chr(13), chr(10),
                                     chr(0x2028), chr(0x202E), chr(7)])
    def test_hostile_paths_stay_harmless(self, tmp_path, capsys, bad):
        code, _, err = _run(capsys, ["study", "missing" + bad + "x" + chr(0x5F84) + ".xlsx"])
        assert code == EXIT_USAGE
        assert len(err.strip().splitlines()) == 1
        for ch in (chr(0x1B), chr(0x9B), chr(13), chr(0x2028), chr(0x202E), chr(7)):
            assert ch not in err
        assert f"[U+{ord(bad[0]):04X}]" in err
        assert chr(0x5F84) in err  # an ordinary letter stays as it is

    def test_hostile_output_folder_stays_harmless(self, tmp_path, capsys):
        book = _workbook(tmp_path / "d.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        out = tmp_path / ("no" + chr(0x1B) + "]0;t" + chr(7)) / "r.pdf"
        code, _, err = _run(capsys, ["study", book, "--out", out])
        assert code == EXIT_USAGE
        assert chr(0x1B) not in err and chr(7) not in err
        assert "[U+001B]" in err

    def test_console_path_unit(self):
        assert cli.console_path(CJK_NAME) == CJK_NAME
        assert cli.console_path("a" + chr(0xD800) + "b") == "a" + chr(0xFFFD) + "b"
        assert cli.console_path("a" + chr(10) + "b" + chr(0x200B)) == "a[U+000A]b[U+200B]"
        assert len(cli.console_path("x" * 5000)) < 1100


# ---------------------------------------------------------------------------
# Last wave: Ctrl+C while loading, warnings before a loader crash, messages
# ---------------------------------------------------------------------------
_STOP_ON_IMPORT = """
import sys
class _Stop:
    def find_spec(self, name, path=None, target=None):
        if name == {target!r}:
            raise KeyboardInterrupt
        return None
sys.meta_path.insert(0, _Stop())
"""

#: ``python -m app study ...`` (runpy, as the interpreter does it).
_AS_MODULE = "import runpy; sys.argv = ['app', 'study', 'x.xlsx']; " \
             "runpy.run_module('app', run_name='__main__', alter_sys=True)"
#: What the ``spc-analyzer`` console script runs.
_AS_SCRIPT = "sys.argv = ['spc-analyzer', 'study', 'x.xlsx']; from app.cli import main; " \
             "sys.exit(main())"


class TestLastWave:
    @pytest.mark.parametrize("target, entry", [
        ("app.cli", _AS_MODULE),                    # the import in app/__main__.py
        ("app.services.study", _AS_MODULE),         # a library loading inside app.cli
        ("app.services.study", _AS_SCRIPT),
        ("reportlab.platypus", _AS_SCRIPT),
    ])
    def test_ctrl_c_while_loading_is_one_line_and_130(self, tmp_path, target, entry):
        import os
        import subprocess

        root = Path(__file__).resolve().parent.parent
        code = _STOP_ON_IMPORT.format(target=target) + entry
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=str(tmp_path), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=300,
            env={**os.environ, "MPLBACKEND": "Agg", "PYTHONPATH": str(root)},
        )
        assert result.returncode == 130, result.stderr
        assert result.stderr.strip() == "Interrupted.", result.stderr
        assert result.stdout == ""

    def test_warnings_before_a_loader_crash_are_printed_first(self, tmp_path, capsys,
                                                               monkeypatch):
        book = _workbook(tmp_path / "w.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])

        def crash(*args, **kwargs):
            warnings.warn("Unknown extension is not supported", UserWarning)
            raise RuntimeError("reader broke")

        monkeypatch.setattr(cli, "load_study", crash)
        code, _, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().splitlines() == [
            "note: UserWarning: Unknown extension is not supported",
            "error: unexpected RuntimeError: reader broke",
        ]

    def test_loader_message_is_cleaned_as_console_text(self, tmp_path, capsys, monkeypatch):
        from app.services.study_loader import StudyInput

        book = _workbook(tmp_path / "m.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])
        bad = StudyInput(ok=False, error="Specs header \x1b[31mred\tcell \u5f84")
        monkeypatch.setattr(cli, "load_study", lambda *a, **k: bad)
        code, _, err = _run(capsys, ["study", book])
        assert code == EXIT_USAGE
        # console_text: tab as " ⇥ ", a letter without a glyph in the report font as a code
        assert err.strip().splitlines() == ["error: Specs header [U+001B][31mred ⇥ cell [U+5F84]"]

    @pytest.mark.parametrize("exc", [MemoryError(), RuntimeError("   "), KeyError()])
    def test_exception_without_a_message_names_its_type(self, tmp_path, capsys, monkeypatch,
                                                        exc):
        book = _workbook(tmp_path / "e.xlsx", {"Boy": DATA["Boy"]}, [SPEC_ROWS[1]])

        def boom(*args, **kwargs):
            raise exc

        monkeypatch.setattr(cli, "run_study", boom)
        code, _, err = _run(capsys, ["study", book, "--quiet"])
        assert code == EXIT_USAGE
        assert err.strip().splitlines() == [
            f"error: unexpected {type(exc).__name__} (no details given)."]
