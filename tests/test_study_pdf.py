"""One PDF for a capability study (Task 4).

Every check builds a real PDF from a real study (``run_study``) and reads it
back with pypdf. The hostile-input tests feed characteristic names, units,
error texts and loader warnings that carry ReportLab markup, control
characters and very long text, and check that the PDF is produced, shows the
text as text (cleaned or clipped as documented) and embeds no link, external
resource or unexpected image.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
from unittest import mock

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader
from reportlab.platypus import SimpleDocTemplate, Table

from app.reporting.pdf_report import HEADING_TEXT_LIMIT, _num, clean_text
from app.reporting.study_pdf import (
    DEFAULT_TITLE,
    MAX_LISTED_ITEMS,
    STATUS_LABELS,
    SUMMARY_KEYS,
    StudyMeta,
    build_study_pdf_bytes,
    summary_rows,
    summary_table,
)
from app.services.study import CharacteristicSpec, StudyStatus, run_study

UNICODE_TEXT = "ığşİçöüĞŞ σ ≥ −"


def _normal(seed: int, mean: float, sd: float, n: int) -> list[float]:
    return [round(float(v), 4) for v in np.random.RandomState(seed).normal(mean, sd, n)]


def _unstable() -> list[float]:
    values = _normal(42, 10.0, 0.4, 100)
    values[50] = 14.0
    return values


#: Column data giving every status (same recipes as tests/test_study_service.py).
COLUMNS = {
    "Alpha capable": _normal(42, 10.0, 0.4, 100),
    "Bravo marginal": _normal(43, 10.0, 0.29, 100),
    "Charlie not capable": _normal(10, 10.0, 0.5, 100),
    "Delta unstable": _unstable(),
    "Echo flat": [10.0] * 100,
}
SPECS = (
    CharacteristicSpec("Alpha capable", lsl=8.0, usl=12.0, unit="mm"),
    CharacteristicSpec("Bravo marginal", lsl=9.0, usl=11.0, unit="mm"),
    CharacteristicSpec("Charlie not capable", lsl=9.0, usl=11.0, unit="mm"),
    CharacteristicSpec("Foxtrot missing", lsl=9.0, usl=11.0),
    CharacteristicSpec("Delta unstable", lsl=8.0, usl=12.0),
    CharacteristicSpec("Echo flat", lsl=8.0, usl=12.0),
)
EXPECTED = {
    "Alpha capable": StudyStatus.CAPABLE,
    "Bravo marginal": StudyStatus.MARGINAL,
    "Charlie not capable": StudyStatus.NOT_CAPABLE,
    "Foxtrot missing": StudyStatus.FAILED,
    "Delta unstable": StudyStatus.UNSTABLE,
    "Echo flat": StudyStatus.INDETERMINATE,
}
META = StudyMeta(title="Bracket study", part_id="P-77", customer="ACME", prepared_by="QA",
                 timestamp="2026-01-15 08:30", notes="First article.")


def _frame(columns: dict) -> pd.DataFrame:
    length = max(len(v) for v in columns.values())
    return pd.DataFrame({k: list(v) + [None] * (length - len(v)) for k, v in columns.items()})


def _pages(data: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def study():
    s = run_study(_frame({**COLUMNS, "Unlisted column": _normal(1, 5.0, 0.1, 100)}), SPECS,
                  source_name="bracket.xlsx")
    assert {r.spec.name: r.status for r in s.results} == EXPECTED
    return s


@pytest.fixture(scope="module")
def pdf(study) -> bytes:
    return build_study_pdf_bytes(study, META, warnings=("Column 'X' was not recognised.",))


@pytest.fixture(scope="module")
def pages(pdf) -> list[str]:
    return _pages(pdf)


def _front(pages: list[str]) -> str:
    """Text before the first characteristic section (cover, summary, lists)."""
    text = " ".join(pages)
    return text[: text.index("1. Data & Methodology")]


# ---------------------------------------------------------------------------
# summary_rows / summary_table
# ---------------------------------------------------------------------------
class TestSummaryRows:
    def test_keys_are_exactly_the_documented_list(self, study):
        rows = summary_rows(study)
        assert len(rows) == len(SPECS)
        for row in rows:
            assert tuple(row) == SUMMARY_KEYS
        assert SUMMARY_KEYS == ("rank", "name", "unit", "n", "chart", "stable",
                                "cp", "cpk", "pp", "ppk", "status", "note")

    def test_ranked_order_and_raw_values(self, study):
        rows = summary_rows(study)
        assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
        assert [r["name"] for r in rows] == [study.results[i].spec.name for i in study.ranked]
        assert [r["status"] for r in rows] == [study.results[i].status.value for i in study.ranked]
        for row, i in zip(rows, study.ranked):
            result = study.results[i]
            if result.bundle is None:
                assert row["cp"] is row["cpk"] is row["pp"] is row["ppk"] is None
                assert row["n"] is None and row["stable"] is None and row["chart"] == ""
                assert row["note"] == result.outcome.error
                continue
            cap = result.outcome.capability
            assert row["cpk"] == cap.capability.cpk and row["ppk"] == cap.performance.cpk
            assert row["cp"] == cap.capability.cp and row["pp"] == cap.performance.cp
            assert row["n"] == result.outcome.n_used
            assert row["stable"] is result.outcome.stability.is_stable
            assert row["chart"] == result.bundle.methodology.chart_type

    def test_non_finite_indices_print_readably(self, study):
        header, rows = summary_table(study)
        flat = next(r for r in rows if r[1] == "Echo flat")
        assert flat[10] == STATUS_LABELS["indeterminate"] == "Not assessable"
        assert flat[9] in ("+inf", "-inf", "NaN")
        failed = next(r for r in rows if r[1] == "Foxtrot missing")
        assert failed[10] == "Not analysed" and failed[7] == "n/a"
        assert header[0] == "#" and len(header) == len(SUMMARY_KEYS)

    def test_dropped_subgroups_get_a_note(self):
        values = _normal(5, 10.0, 0.3, 100)
        values[12] = None
        s = run_study(_frame({"G": values}), [CharacteristicSpec("G", lsl=8.0, usl=12.0)])
        (row,) = summary_rows(s)
        assert row["note"] == "1 incomplete subgroup left out"


# ---------------------------------------------------------------------------
# The PDF
# ---------------------------------------------------------------------------
class TestStudyPdf:
    def test_page_count(self, study, pages):
        analysed = sum(r.bundle is not None for r in study.results)
        assert analysed == 5
        assert len(pages) >= 2 + analysed

    def test_cover(self, pages):
        first = pages[0]
        for text in ("Bracket study", "P-77", "ACME", "QA", "2026-01-15 08:30", "bracket.xlsx",
                     "First article."):
            assert text in first, text
        for label in STATUS_LABELS.values():
            assert label in first

    def test_names_in_ranked_order_on_the_first_pages(self, study, pages):
        front = _front(pages)
        start = front.index("Summary")
        pos = start
        for i in study.ranked:
            pos = front.index(study.results[i].spec.name, pos)
            pos += 1

    def test_cpk_and_ppk_with_three_decimals(self, study, pages):
        text = " ".join(pages)
        front = _front(pages)
        for r in study.results:
            if r.bundle is None:
                continue
            cap = r.bundle.capability
            assert cap is r.outcome.capability
            for value in (cap.capability.cpk, cap.performance.cpk):
                shown = _num(value, 3)
                assert shown in front, (r.spec.name, shown)   # summary table
                assert shown in text

    def test_failure_reason_in_not_analysed(self, study, pages):
        front = _front(pages)
        section = front[front.index("could not be analysed"):]
        ghost = next(r for r in study.results if r.status is StudyStatus.FAILED)
        assert _squash(ghost.outcome.error) in _squash(section)
        assert "Unlisted column" in section

    def test_loader_warnings_are_listed(self, pages):
        front = _front(pages)
        assert "Notes from reading the files" in front
        assert "Column 'X' was not recognised." in front

    def test_footer_on_every_page(self, pages):
        for n, page in enumerate(pages, start=1):
            assert f"Page {n}" in page
            assert "Bracket study" in page

    def test_section_heading_per_analysed_characteristic(self, study, pages):
        text = " ".join(pages)
        for rank, i in enumerate(study.ranked, start=1):
            r = study.results[i]
            heading = f"{rank}. {r.spec.name}" + (f" ({r.spec.unit})" if r.spec.unit else "")
            assert (heading in text) is (r.bundle is not None), heading

    def test_appendix_once(self, pages):
        assert sum(p.count("7. Technical Appendix") for p in pages) == 1

    def test_calculations_optional(self, study):
        assert "8. Calculations" in " ".join(_pages(
            build_study_pdf_bytes(study, include_calculations=True)))

    def test_default_title(self, study):
        pages = _pages(build_study_pdf_bytes(study))
        assert DEFAULT_TITLE in pages[0] and DEFAULT_TITLE in pages[-1]

    def test_one_characteristic(self):
        s = run_study(_frame({"Only": COLUMNS["Alpha capable"]}),
                      [CharacteristicSpec("Only", lsl=8.0, usl=12.0)])
        pages = _pages(build_study_pdf_bytes(s))
        assert len(pages) >= 3 and "1. Only" in " ".join(pages)

    def test_all_failed(self):
        s = run_study(_frame({"A": [1.0] * 10}),
                      [CharacteristicSpec("Nope", lsl=1.0, usl=2.0),
                       CharacteristicSpec("A", error="Row 3: the LSL is not a number.")])
        assert not s.ok
        text = " ".join(_pages(build_study_pdf_bytes(s)))
        assert "Row 3: the LSL is not a number." in text
        assert "Column 'Nope' was not found in the data." in text
        assert "Technical Appendix" not in text

    def test_empty_study(self):
        s = run_study(_frame({"A": [1.0]}), [])
        assert "nothing to analyse" in " ".join(_pages(build_study_pdf_bytes(s)))

    def test_figures_are_closed(self, study):
        import matplotlib.pyplot as plt

        plt.close("all")
        build_study_pdf_bytes(study)
        assert plt.get_fignums() == []

    def test_unicode_name_in_a_plain_summary_cell(self):
        s = run_study(_frame({UNICODE_TEXT: COLUMNS["Alpha capable"]}),
                      [CharacteristicSpec(UNICODE_TEXT, lsl=8.0, usl=12.0, unit="µm")])
        captured: list[list] = []
        real = SimpleDocTemplate.build

        def capture(self, flowables, *a, **k):
            captured.append(list(flowables))
            return real(self, flowables, *a, **k)

        with mock.patch.object(SimpleDocTemplate, "build", capture):
            data = build_study_pdf_bytes(s)
        summary = next(f for f in captured[0]
                       if isinstance(f, Table) and f._cellvalues[0][0] == "#")
        assert summary._cellvalues[1][1] == UNICODE_TEXT          # a plain string cell
        assert summary._cellStyles[1][1].fontname == "DejaVuSans"
        pages = _pages(data)
        assert UNICODE_TEXT in _front(pages)
        assert f"1. {UNICODE_TEXT} (µm)" in " ".join(pages)

    def test_no_services_import_at_run_time(self):
        code = ("import sys, app.reporting.study_pdf; "
                "assert not [m for m in sys.modules if m.startswith('app.services')]")
        subprocess.run([sys.executable, "-c", code], check=True)


# ---------------------------------------------------------------------------
# Hostile text from the customer's file
# ---------------------------------------------------------------------------
HOSTILE_NAMES = [
    '<img src="file:///C:/Windows/win.ini"/>',
    '<a href="http://x">t</a>',
    "</para><para>",
    "&lt;b&gt;",
    "<",
    "&",
    "W" * 100_000,
    "first line\nsecond line",
    "abc\u202edef",
    "直径 🔧",
]
CJK_NAME = "直径 🔧"
HOSTILE_UNIT = '<font name="Courier">u</font>\t$\\frac{'
HUGE_ERROR = ('<a href="http://evil">click</a> &amp; <img src="x.png"/> ' * 4000)[:131_072]


def _shown(text: str, limit: int) -> str:
    """How a name is printed: cleaned, and clipped beyond ``limit`` characters."""
    cleaned = clean_text(text)
    return cleaned if len(cleaned) <= limit else cleaned[:limit]


@pytest.fixture(scope="module")
def hostile():
    columns = {name: _normal(60 + k, 10.0, 0.3, 50) for k, name in enumerate(HOSTILE_NAMES)}
    specs = [CharacteristicSpec(name, lsl=9.0, usl=11.0, unit=HOSTILE_UNIT if k == 0 else None)
             for k, name in enumerate(HOSTILE_NAMES)]
    specs += [
        CharacteristicSpec('<a href="http://y">missing</a>', lsl=1.0, usl=2.0),
        CharacteristicSpec("Broken & <b>", error=HUGE_ERROR),
    ]
    s = run_study(_frame(columns), specs, source_name='<img src="evil.png"/>.xlsx')
    analysed = sum(r.bundle is not None for r in s.results)
    assert analysed == len(HOSTILE_NAMES)
    warnings = ['<a href="http://w">warn</a>\nline two'] + [f"note {i}" for i in range(250)]
    meta = StudyMeta(title='<a href="http://t">T</a>\nstudy', notes=HUGE_ERROR, part_id="</para>")
    data = build_study_pdf_bytes(s, meta, warnings=warnings, include_calculations=True)
    return s, data


class TestHostileText:
    def test_pdf_is_produced(self, hostile):
        _, data = hostile
        assert data[:5] == b"%PDF-"

    def test_text_is_printed_as_text(self, hostile):
        s, data = hostile
        text = _squash(" ".join(_pages(data)))
        for name in HOSTILE_NAMES:
            if name == CJK_NAME:
                continue  # DejaVu Sans has no CJK glyphs: the PDF builds, the glyphs are blank
            assert _squash(_shown(name, HEADING_TEXT_LIMIT)) in text, name[:40]
        assert "truncated" in text
        assert _squash("first line ↵ second line") in text
        assert "abc[U+202E]def" in text
        assert _squash('<a href="http://y">missing</a>') in text
        assert _squash('<a href="http://w">warn</a> ↵ line two') in text
        assert _squash('<a href="http://t">T</a> ↵ study') in text          # footer title
        assert _squash('<font name="Courier">u</font> ⇥ $\\frac{') in text    # unit, heading

    def test_long_lists_are_capped(self, hostile):
        _, data = hostile
        text = " ".join(_pages(data))
        assert f"and {251 - MAX_LISTED_ITEMS} more notes not listed" in text

    def test_no_link_annotation_or_external_resource(self, hostile):
        s, data = hostile
        reader = PdfReader(io.BytesIO(data))
        n_images = 0
        for page in reader.pages:
            assert "/Annots" not in page, "a link annotation was embedded"
            xobjects = page["/Resources"].get("/XObject") or {}
            for obj in xobjects.values():
                obj = obj.get_object()
                assert obj["/Subtype"] == "/Image"
                n_images += 1
        assert b"/URI" not in data and b"/Launch" not in data and b"/GoToR" not in data
        assert b"win.ini" not in data and b"evil" not in data
        # two control charts per analysed characteristic, nothing else
        assert n_images == 2 * sum(r.bundle is not None for r in s.results)

    def test_courier_font_tag_was_not_obeyed(self, hostile):
        _, data = hostile
        for page in PdfReader(io.BytesIO(data)).pages:
            fonts = page["/Resources"].get("/Font") or {}
            for f in fonts.values():
                assert "Courier" not in str(f.get_object()["/BaseFont"])
