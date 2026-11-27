"""The synthetic example study (``examples/study_shaft.xlsx``) and its sample report.

The workbook is made by ``tools/make_sample_study.py``. These tests run that
script again and compare the cells with the workbook in the repository, so the
file cannot drift from the script; they then push the workbook through the
loader and the study and check that each characteristic shows the status it
was built for, and that the committed sample PDF opens and carries the names.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.cli import EXIT_PARTIAL, format_table, main
from app.reporting.study_pdf import StudyMeta, build_study_pdf_bytes, summary_table
from app.services.study import StudyOptions, StudyStatus, run_study
from app.services.study_loader import load_study

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "make_sample_study.py"
WORKBOOK = ROOT / "examples" / "study_shaft.xlsx"
SAMPLE_PDF = ROOT / "docs" / "samples" / "study_shaft_en.pdf"
README = ROOT / "README.md"
SAMPLE_TITLE = "Capability study: turned shaft (synthetic data)"
SAMPLE_PART = "SHAFT-001"

NAMES = (
    "Ø25 h6 çap",
    "Boy 120",
    "Kanal genişliği 8",
    "Yatak çapı Ø30",
    "Yüzey pürüzlülüğü Ra",
    "Sertlik",
)
FAILED_NAME = "Eş eksenlilik"


def _cells(path: Path) -> dict[str, list[tuple]]:
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        return {name: [tuple(row) for row in book[name].iter_rows(values_only=True)]
                for name in book.sheetnames}
    finally:
        book.close()


@pytest.fixture(scope="module")
def study():
    loaded = load_study(WORKBOOK.read_bytes(), WORKBOOK.name)
    assert loaded.ok, loaded.error
    assert loaded.warnings == ()
    outcome = run_study(loaded.frame, loaded.specs, StudyOptions(), source_name=WORKBOOK.name)
    return loaded, outcome


class TestWorkbookMatchesScript:
    def test_regenerated_cells_equal_the_committed_workbook(self, tmp_path):
        out = tmp_path / "regenerated.xlsx"
        done = subprocess.run([sys.executable, str(SCRIPT), "--out", str(out)],
                              capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        assert _cells(out) == _cells(WORKBOOK)

    def test_sheets_and_shape(self):
        cells = _cells(WORKBOOK)
        assert list(cells) == ["Data", "Specs"]
        data = cells["Data"]
        assert data[0] == NAMES
        assert len(data) == 1 + 25 * 5                      # header + 25 subgroups of 5
        assert [row[0] for row in cells["Specs"][1:]] == [*NAMES, FAILED_NAME]


class TestStatuses:
    def test_each_characteristic_shows_the_status_it_was_built_for(self, study):
        _, outcome = study
        by_name = {r.spec.name: r for r in outcome.results}
        assert [r.spec.name for r in outcome.results] == [*NAMES, FAILED_NAME]
        assert by_name["Ø25 h6 çap"].status is StudyStatus.CAPABLE
        assert by_name["Boy 120"].status is StudyStatus.MARGINAL
        assert by_name["Kanal genişliği 8"].status is StudyStatus.NOT_CAPABLE
        assert by_name["Yatak çapı Ø30"].status is StudyStatus.UNSTABLE
        assert by_name["Yüzey pürüzlülüğü Ra"].status is StudyStatus.CAPABLE
        assert by_name["Sertlik"].status is StudyStatus.CAPABLE
        assert by_name[FAILED_NAME].status is StudyStatus.FAILED
        assert "not found" in by_name[FAILED_NAME].outcome.error

    def test_at_least_five_of_the_six_statuses_appear(self, study):
        _, outcome = study
        shown = {r.status for r in outcome.results}
        required = {StudyStatus.FAILED, StudyStatus.UNSTABLE, StudyStatus.NOT_CAPABLE,
                    StudyStatus.MARGINAL, StudyStatus.CAPABLE}
        assert required <= shown

    def test_the_statuses_are_not_borderline(self, study):
        """The generator leaves margin: for the characteristics meant to be in control,
        every point is at least 5% of the half-width away from a control limit and
        no index sits within 0.05 of a band edge (1.00, 1.33, 1.67)."""
        _, outcome = study
        for r in outcome.results:
            if not r.outcome.ok or r.status is StudyStatus.UNSTABLE:
                continue
            pair = r.outcome.chart_pair
            for chart in (pair.location, pair.dispersion):
                half = chart.ucl - chart.center_line
                assert (chart.ucl - chart.points.max()) / half >= 0.05, (r.spec.name, "UCL")
                if chart.lcl > 0:
                    assert (chart.points.min() - chart.lcl) / half >= 0.05, (r.spec.name, "LCL")
            cap = r.outcome.capability
            indices = [cap.capability.cp, cap.capability.cpk, cap.performance.cp, cap.performance.cpk]
            for value in (v for v in indices if v is not None):
                for edge in (1.00, 1.33, 1.67):
                    assert abs(value - edge) >= 0.05, (r.spec.name, value, edge)

    def test_the_clean_characteristics_carry_no_warning(self, study):
        """Nothing in the report of the two well-behaved characteristics contradicts its status."""
        _, outcome = study
        for name in ("Ø25 h6 çap", "Sertlik"):
            r = next(x for x in outcome.results if x.spec.name == name)
            assert r.outcome.capability.warnings == (), name
            assert r.outcome.normality.normal is True, name
            assert all(c.severity.value in ("info", "notice") for c in r.outcome.interpretation.conclusions), name
            assert all(x.severity.value == "info" for x in r.outcome.interpretation.recommendations), name

    def test_unstable_characteristic_has_good_indices(self, study):
        """The lesson of the shaft bearing: Cpk above 1.33, yet not in control."""
        _, outcome = study
        bearing = next(r for r in outcome.results if r.spec.name == "Yatak çapı Ø30")
        assert bearing.outcome.capability.capability.cpk > 1.33
        assert not bearing.outcome.stability.is_stable

    def test_blank_cell_in_the_middle_leaves_out_its_whole_subgroup(self, study):
        _, outcome = study
        length = next(r for r in outcome.results if r.spec.name == "Boy 120")
        assert length.dropped_subgroups == ((60, 64),)
        assert length.outcome.n_used == 120
        assert any("subgroup excluded because it was incomplete" in n for n in length.bundle.methodology.exclusion_notes)

    def test_hardness_is_individuals_with_cells_left_out(self, study):
        _, outcome = study
        hardness = next(r for r in outcome.results if r.spec.name == "Sertlik")
        assert hardness.subgroup_size == 1
        assert hardness.chart_kind.value == "imr"
        assert hardness.outcome.n_used == 121               # 125 minus 3 blank and 1 text cell
        reasons = " ".join(hardness.bundle.methodology.exclusion_notes)
        assert "ölçülmedi" in reasons

    def test_roughness_is_one_sided_and_not_normal(self, study):
        _, outcome = study
        ra = next(r for r in outcome.results if r.spec.name == "Yüzey pürüzlülüğü Ra")
        assert ra.spec.lsl is None and ra.spec.usl == 1.6
        assert ra.outcome.normality.normal is False


class TestSampleReport:
    def test_report_text_carries_the_unicode_names(self, study):
        loaded, outcome = study
        pdf = build_study_pdf_bytes(outcome, StudyMeta(title=SAMPLE_TITLE, part_id=SAMPLE_PART),
                                    warnings=loaded.warnings)
        reader_text = _pdf_text(pdf)
        for name in (*NAMES, FAILED_NAME):
            assert name in reader_text
        assert "µm" in reader_text and "SHAFT-001" in reader_text

    def test_committed_sample_pdf_opens_and_shows_the_study(self):
        assert SAMPLE_PDF.is_file()
        reader = PdfReader(str(SAMPLE_PDF))
        assert len(reader.pages) >= 8                       # cover and summary, then 6 sections
        first = reader.pages[0].extract_text()
        assert "Capability study: turned shaft (synthetic data)" in first
        assert "SHAFT-001" in first and "study_shaft.xlsx" in first
        for status in ("Unstable", "Not capable", "Marginal", "Capable", "Not analysed"):
            assert status in first
        text = "\n".join(page.extract_text() for page in reader.pages)
        for name in (*NAMES, FAILED_NAME):
            assert name in text

    def test_command_from_the_readme_writes_a_report(self, tmp_path, capsys):
        out = tmp_path / "shaft_report.pdf"
        code = main(["study", str(WORKBOOK), "--out", str(out),
                     "--title", SAMPLE_TITLE, "--part-id", SAMPLE_PART])
        assert code == EXIT_PARTIAL                         # one characteristic has no data column
        assert out.is_file() and len(PdfReader(str(out)).pages) >= 8
        captured = capsys.readouterr()
        assert "Not analysed" in captured.out and "Unstable" in captured.out and "Capable" in captured.out
        for line in _readme_blocks()[1]:                    # the standard error lines shown in the README
            assert line in captured.err.splitlines()

    def test_summary_text_of_the_committed_pdf_is_what_the_code_makes_today(self, study):
        loaded, outcome = study
        fresh = build_study_pdf_bytes(outcome, StudyMeta(title=SAMPLE_TITLE, part_id=SAMPLE_PART),
                                      warnings=loaded.warnings)
        committed = _first_page(PdfReader(str(SAMPLE_PDF)))
        assert _first_page(PdfReader(io.BytesIO(fresh))) == committed
        assert "Eş eksenlilik" in committed and "Not analysed" in committed


class TestReadme:
    def test_the_output_table_in_the_readme_is_the_real_summary(self, study):
        _, outcome = study
        header, rows = summary_table(outcome)
        real = [line.rstrip() for line in format_table(header, rows)]
        shown = _readme_blocks()[0]
        assert shown[: len(real)] == real
        assert shown[len(real):] == ["", "Report:  <repository>/shaft_report.pdf"]


def _readme_blocks() -> tuple[list[str], list[str]]:
    """The two output blocks under the sample command in the README, as lines.

    The first starts with the table header, the second with the progress line.
    """
    blocks: list[str] = []
    current: list[str] = []
    inside = False
    for line in README.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            if inside:
                blocks.append("\n".join(current))
                current = []
            inside = not inside
        elif inside:
            current.append(line)
    table = next(b for b in blocks if b.startswith("#  Characteristic"))
    stderr = next(b for b in blocks if b.startswith("Analysing "))
    return table.split("\n"), stderr.split("\n")


def _first_page(reader: PdfReader) -> str:
    """Text of the first page without the time of the report."""
    text = reader.pages[0].extract_text()
    return re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC", "<time>", text)


def _pdf_text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
