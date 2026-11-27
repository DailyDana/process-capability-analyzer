"""The synthetic example study (``examples/study_shaft.xlsx``) and its sample report.

The workbook is made by ``tools/make_sample_study.py``. These tests run that
script again and compare the cells with the workbook in the repository, so the
file cannot drift from the script; they then push the workbook through the
loader and the study and check that each characteristic shows the status it
was built for, and that the committed sample PDF opens and carries the names.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.cli import EXIT_PARTIAL, main
from app.reporting.study_pdf import StudyMeta, build_study_pdf_bytes
from app.services.study import StudyOptions, StudyStatus, run_study
from app.services.study_loader import load_study

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "make_sample_study.py"
WORKBOOK = ROOT / "examples" / "study_shaft.xlsx"
SAMPLE_PDF = ROOT / "docs" / "samples" / "study_shaft_en.pdf"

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
        assert by_name["Yüzey pürüzlülüğü Ra"].status in (StudyStatus.CAPABLE, StudyStatus.MARGINAL)
        assert by_name["Sertlik"].status is not StudyStatus.FAILED
        assert by_name[FAILED_NAME].status is StudyStatus.FAILED
        assert "not found" in by_name[FAILED_NAME].outcome.error

    def test_at_least_five_of_the_six_statuses_appear(self, study):
        _, outcome = study
        shown = {r.status for r in outcome.results}
        required = {StudyStatus.FAILED, StudyStatus.UNSTABLE, StudyStatus.NOT_CAPABLE,
                    StudyStatus.MARGINAL, StudyStatus.CAPABLE}
        assert required <= shown

    def test_the_statuses_are_not_borderline(self, study):
        """The generator has margin: no governing index sits next to a threshold."""
        _, outcome = study
        for r in outcome.results:
            if r.governing_index is None or r.status is StudyStatus.UNSTABLE:
                continue
            assert abs(r.governing_index - 1.00) > 0.1, r.spec.name
            assert abs(r.governing_index - 1.33) > 0.1, r.spec.name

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
        pdf = build_study_pdf_bytes(outcome, StudyMeta(title="Capability study: turned shaft (synthetic data)",
                                                       part_id="SHAFT-001"),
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
                     "--title", "Capability study: turned shaft (synthetic data)",
                     "--part-id", "SHAFT-001"])
        assert code == EXIT_PARTIAL                         # one characteristic has no data column
        assert out.is_file() and len(PdfReader(str(out)).pages) >= 8
        table = capsys.readouterr().out
        assert "Not analysed" in table and "Unstable" in table and "Capable" in table


def _pdf_text(pdf: bytes) -> str:
    import io
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
