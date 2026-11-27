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
import math
import re
import subprocess
import sys
from unittest import mock

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader
from reportlab.platypus import SimpleDocTemplate, Table

from app.reporting.pdf_report import HEADING_TEXT_LIMIT, PARAGRAPH_TEXT_LIMIT, _num, clean_text
from app.reporting.study_pdf import (
    DEFAULT_TITLE,
    MAX_LISTED_ITEMS,
    STATUS_LABELS,
    STUDY_MAX_EXCLUSION_NOTES,
    UNNAMED,
    _FRAME_WIDTH,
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
        front = _front(pages)
        summary = front[front.index("Worst first"):]
        text = " ".join(pages)
        names = [study.results[i].spec.name for i in study.ranked]
        for rank, i in enumerate(study.ranked, start=1):
            r = study.results[i]
            if r.bundle is None:
                continue
            cap = r.bundle.capability
            assert cap is r.outcome.capability
            cpk, ppk = _num(cap.capability.cpk, 3), _num(cap.performance.cpk, 3)
            # summary table: in this characteristic's own row, Cpk before Ppk
            start = summary.index(r.spec.name)
            end = summary.index(names[rank], start) if rank < len(names) else len(summary)
            row = summary[start:end]
            assert re.search(rf"{re.escape(cpk)}\s.*{re.escape(ppk)}\s", row + " ", re.S), (r.spec.name, row)
            # the characteristic's own section: Cpk and Ppk rows of the capability tables
            sec_start = text.index(f"{rank}. {r.spec.name}")
            sec_end = min([text.find(f"{k}. {n}", sec_start) for k, n in enumerate(names, 1)
                           if k > rank and text.find(f"{k}. {n}", sec_start) > 0]
                          + [text.index("7. Technical Appendix")])
            section = text[sec_start:sec_end]
            assert re.search(rf"Cpk\s+{re.escape(cpk)}", section), (r.spec.name, cpk)
            assert re.search(rf"Ppk\s+{re.escape(ppk)}", section), (r.spec.name, ppk)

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
HOSTILE_UNIT = '<font name="Courier">u</font>\t$\\frac{'
HUGE_ERROR = ('<a href="http://evil">click</a> &amp; <img src="x.png"/> ' * 4000)[:131_072]


#: Keys whose presence anywhere in the PDF object graph means a link, an action,
#: script or an embedded/external file.
FORBIDDEN_KEYS = frozenset({"/Annots", "/URI", "/Launch", "/GoToR", "/GoToE", "/JavaScript", "/JS",
                            "/OpenAction", "/AA", "/EmbeddedFile", "/EmbeddedFiles", "/SubmitForm",
                            "/ImportData", "/RichMedia"})


def _object_keys(reader: PdfReader) -> set[str]:
    """Every dictionary key and name value reachable from the trailer."""
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject

    seen: set[tuple[int, int]] = set()
    found: set[str] = set()
    stack = [reader.trailer]
    while stack:
        obj = stack.pop()
        if isinstance(obj, IndirectObject):
            ref = (obj.idnum, obj.generation)
            if ref in seen:
                continue
            seen.add(ref)
            stack.append(obj.get_object())
        elif isinstance(obj, DictionaryObject):
            for k, v in obj.items():
                found.add(str(k))
                stack.append(v)
        elif isinstance(obj, ArrayObject):
            stack.extend(obj)
        elif isinstance(obj, NameObject):
            found.add(str(obj))
    return found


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
            assert _squash(_shown(name, HEADING_TEXT_LIMIT)) in text, name[:40]
        # no glyph in DejaVu Sans: shown as code points, not as blank boxes
        assert "[U+76F4][U+5F84][U+1F527]" in text
        assert "truncated" in text
        assert _squash("first line ↵ second line") in text
        assert "abc[U+202E]def" in text
        assert _squash('<a href="http://y">missing</a>') in text
        assert _squash('<a href="http://w">warn</a> ↵ line two') in text
        assert _squash('<a href="http://t">T</a> ↵ study') in text          # footer title
        assert _squash('<font name="Courier">u</font> ⇥ $\\frac{') in text    # unit, heading

    def test_short_names_in_their_own_heading(self, hostile):
        s, data = hostile
        lines = {ln.strip() for page in _pages(data) for ln in page.splitlines()}
        for row in summary_rows(s):
            if row["name"] in ("<", "&", "&lt;b&gt;", "</para><para>"):
                assert f"{row['rank']}. {row['name']}" in lines, row["name"]

    def test_long_lists_are_capped(self, hostile):
        _, data = hostile
        text = " ".join(_pages(data))
        assert f"and {251 - MAX_LISTED_ITEMS} more notes not listed" in text

    def test_no_link_annotation_or_external_resource(self, hostile):
        s, data = hostile
        reader = PdfReader(io.BytesIO(data))
        keys = _object_keys(reader)
        assert not keys & FORBIDDEN_KEYS, keys & FORBIDDEN_KEYS
        n_images = 0
        for page in reader.pages:
            xobjects = page["/Resources"].get("/XObject") or {}
            for obj in xobjects.values():
                obj = obj.get_object()
                assert obj["/Subtype"] == "/Image"
                assert "/F" not in obj and "/FFilter" not in obj   # no external image file
                n_images += 1
        # two control charts per analysed characteristic, nothing else
        assert n_images == 2 * sum(r.bundle is not None for r in s.results)
        # the only text in the document information is the clean title and author
        info = {k: str(v) for k, v in (reader.metadata or {}).items()}
        assert info["/Title"] == '<a href="http://t">T</a> ↵ study'
        assert not any("win.ini" in v or "evil" in v for v in info.values())

    def test_courier_font_tag_was_not_obeyed(self, hostile):
        _, data = hostile
        for page in PdfReader(io.BytesIO(data)).pages:
            fonts = page["/Resources"].get("/Font") or {}
            for f in fonts.values():
                assert "Courier" not in str(f.get_object()["/BaseFont"])


# ---------------------------------------------------------------------------
# Layout of the summary table and long lists (fix round 1)
# ---------------------------------------------------------------------------
def _captured_story(study, **kwargs) -> tuple[list, bytes]:
    captured: list[list] = []
    real = SimpleDocTemplate.build

    def capture(self, flowables, *a, **k):
        captured.append(list(flowables))
        return real(self, flowables, *a, **k)

    with mock.patch.object(SimpleDocTemplate, "build", capture):
        data = build_study_pdf_bytes(study, **kwargs)
    return captured[0], data


def _summary(story: list) -> Table:
    return next(f for f in story if isinstance(f, Table) and f._cellvalues[0][0] == "#")


@pytest.fixture(scope="module")
def wide_study():
    """12+ characteristics, n >= 1000, X-bar/S, negative, large and infinite indices."""
    rng = np.random.RandomState(9)
    cols, specs = {}, []
    for k in range(10):
        cols[f"Char {k:02d}"] = list(np.round(rng.normal(10.0, 0.3, 1200), 4))
        specs.append(CharacteristicSpec(f"Char {k:02d}", lsl=8.5, usl=11.5, unit="mm",
                                        subgroup_size=10 if k % 2 else 5))
    cols["Negative small"] = list(np.round(rng.normal(11.55, 0.3, 1200), 4))    # Cpk about -0.05
    specs.append(CharacteristicSpec("Negative small", lsl=8.5, usl=11.5))
    cols["Negative large"] = list(np.round(rng.normal(9000.0, 1.0, 1200), 4))   # far outside
    specs.append(CharacteristicSpec("Negative large", lsl=8.5, usl=11.5))
    cols["Huge"] = list(np.round(10.0 + rng.normal(0, 1e-6, 1200), 7))          # Cp ~ 1e8
    specs.append(CharacteristicSpec("Huge", lsl=-1e3, usl=1e3))
    cols["Twelve"] = list(np.round(rng.normal(12.0, 0.1, 1200), 4))             # Cpk ~ -1.67
    specs.append(CharacteristicSpec("Twelve", lsl=8.5, usl=11.5))
    cols["Constant out"] = [13.0] * 1200                                        # -inf
    specs.append(CharacteristicSpec("Constant out", lsl=8.0, usl=12.0))
    s = run_study(_frame(cols), specs)
    assert len(s.results) >= 12
    return s


class TestSummaryLayout:
    def test_every_plain_cell_fits_its_column(self, wide_study):
        from reportlab.pdfbase.pdfmetrics import stringWidth

        story, _ = _captured_story(wide_study)
        table = _summary(story)
        widths = table._colWidths
        checked = 0
        for r, row in enumerate(table._cellvalues):
            for c, cell in enumerate(row):
                assert isinstance(cell, str), (r, c)
                st = table._cellStyles[r][c]
                room = widths[c] - st.leftPadding - st.rightPadding
                assert stringWidth(cell, st.fontname, st.fontsize) <= room + 1e-6, (r, c, cell)
                checked += 1
        assert checked == len(table._cellvalues) * 11

    def test_indices_shown_with_three_decimals_or_a_short_form(self, wide_study):
        story, _ = _captured_story(wide_study)
        table = _summary(story)
        rows = {row[1]: row for row in table._cellvalues[1:]}
        raw = {r["name"]: r for r in summary_rows(wide_study)}
        assert rows["Constant out"][7] == "-inf"
        for name in ("Negative small", "Twelve", "Char 00"):
            assert rows[name][7] == _num(raw[name]["cpk"], 3)       # ordinary values unchanged
        assert rows["Negative small"][7].startswith("-0.")
        huge = rows["Huge"][6]
        assert "e+" in huge and float(huge) == pytest.approx(raw["Huge"]["cp"], rel=0.05)
        assert float(rows["Negative large"][9]) == pytest.approx(raw["Negative large"]["ppk"], rel=0.05)

    def test_numbers_are_never_cut(self, wide_study, monkeypatch):
        # Realistic maxima: rank 999, n = 9 999 999, very large and very small indices.
        from app.reporting import study_pdf

        real = study_pdf.summary_rows(wide_study)
        fake = []
        values = [-2949.123, 1248.677, 3.3e8, -1.0e300, 5e-324, 99_700.0, -0.125, float("inf"), None]
        for k, row in enumerate(real):
            row = dict(row, rank=999 - k, n=9_999_999 - k, cp=values[k % len(values)],
                       cpk=values[(k + 1) % len(values)], pp=values[(k + 2) % len(values)],
                       ppk=values[(k + 3) % len(values)])
            fake.append(row)
        monkeypatch.setattr(study_pdf, "summary_rows", lambda study: fake)
        table = _summary(study_pdf._summary_flowable(wide_study))
        for row, raw in zip(table._cellvalues[1:], fake):
            assert row[0] == str(raw["rank"]) and row[3] == str(raw["n"])
            for c, key in zip((6, 7, 8, 9), ("cp", "cpk", "pp", "ppk")):
                cell, x = row[c], raw[key]
                assert not cell.endswith("…") and "," not in cell, cell
                if x is None:
                    assert cell == "n/a"
                elif not math.isfinite(x):
                    assert cell in ("+inf", "-inf", "NaN")
                else:
                    # the shortest form keeps one significant digit: within 5 %, or the
                    # 3-decimal rounding of a tiny value
                    assert float(cell) == pytest.approx(x, rel=0.05, abs=5e-4), (cell, x)
        cells = {raw["cp"]: row[6] for row, raw in zip(table._cellvalues[1:], fake)}
        assert cells[-2949.123] == "-2949.1"          # fewer decimals before an exponent
        assert cells[1248.677] == "1248.677"          # no thousands separator
        assert cells[-0.125] == "-0.125"

    def test_ranks_and_counts_are_always_digits(self, wide_study, monkeypatch):
        # Decision 5: rank and n in digits, never an exponent; 4-digit ranks and
        # 7-digit n at full size, larger ones in a smaller font, all inside the cell.
        from reportlab.pdfbase.pdfmetrics import stringWidth

        from app.reporting import study_pdf

        ranks = [1000, 1101, 9999, 12345, 999]
        counts = [10_000_000, 9_999_999, 123_456_789, 1_048_576, 120_000]
        real = study_pdf.summary_rows(wide_study)
        fake = [dict(row, rank=ranks[k % 5], n=counts[k % 5]) for k, row in enumerate(real)]
        monkeypatch.setattr(study_pdf, "summary_rows", lambda study: fake)
        table = _summary(study_pdf._summary_flowable(wide_study))
        widths = table._colWidths
        for r, (row, raw) in enumerate(zip(table._cellvalues[1:], fake), start=1):
            assert row[0] == str(raw["rank"]) and row[3] == str(raw["n"])
            for c in (0, 3):
                st = table._cellStyles[r][c]
                room = widths[c] - st.leftPadding - st.rightPadding
                assert stringWidth(row[c], st.fontname, st.fontsize) <= room + 1e-6, (row[c], st.fontsize)
                full = len(row[c]) <= (4 if c == 0 else 7)
                assert (st.fontsize == study_pdf._SUMMARY_FONT_SIZE) is full, (row[c], st.fontsize)
        assert sum(widths) <= _FRAME_WIDTH + 1e-6

    def test_index_fallback_is_the_exponent_form(self):
        from app.reporting import study_pdf
        from app.reporting.fonts import FONT_REGULAR

        # a column too narrow for every form: the shortest exponent form, never "…"
        assert study_pdf._fit_number(-2949.123, 5.0, FONT_REGULAR, 7.5) == "-3e+03"
        assert study_pdf._fit_number(3.3e8, 5.0, FONT_REGULAR, 7.5) == "3e+08"

    def test_rounding_note_under_the_table(self, study, pages):
        front = _front(pages)
        assert _squash("Status uses the unrounded indices") in _squash(front)
        assert _squash("1.3296 shows as 1.330") in _squash(front)

    def test_rounding_note_stays_with_the_last_row(self, study, monkeypatch):
        # The note follows the table exactly once, on the page of the table's last
        # row, wherever the page break falls (it used to drop alone onto the next page).
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import Spacer

        from app.reporting import study_pdf
        from app.reporting.fonts import register_fonts

        register_fonts()
        real = study_pdf.summary_rows(study)[0]
        fake = [dict(real, rank=k + 1, name=f"Row{k + 1:02d}", note="") for k in range(30)]
        monkeypatch.setattr(study_pdf, "summary_rows", lambda s: fake)
        flowables = study_pdf._summary_flowable(study)
        table = _summary(flowables)
        _, table_height = table.wrap(study_pdf._FRAME_WIDTH, 10_000)
        frame_height = A4[1] - 34 * mm
        for offset in range(int(frame_height - table_height) - 25,
                            int(frame_height - table_height) + 25):
            buf = io.BytesIO()
            SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                              topMargin=16 * mm, bottomMargin=18 * mm).build(
                [Spacer(1, offset), *study_pdf._summary_flowable(study)])
            found = []
            for number, page in enumerate(PdfReader(io.BytesIO(buf.getvalue())).pages):
                def visit(text, cm, tm, font, size, number=number):
                    if text.strip():
                        found.append((number, text.strip(), tm[5] * cm[3] + cm[5]))
                page.extract_text(visitor_text=visit)
            last = [(p, y) for p, t, y in found if t == "Row30"]
            notes = [(p, y) for p, t, y in found if t.startswith("Indices are rounded")]
            assert len(last) == 1 and len(notes) == 1, (offset, last, notes)
            assert notes[0][0] == last[0][0], f"offset {offset}: note on another page"
            assert notes[0][1] < last[0][1], f"offset {offset}: note not under the table"
            names = [t for _, t, _ in found if re.fullmatch(r"Row\d\d", t)]
            assert names == [f"Row{k + 1:02d}" for k in range(30)], offset

    def test_rounding_note_stays_with_the_last_row_on_many_pages(self, study, monkeypatch):
        # Tables of 60-110 rows split more than once; the note still follows the
        # last row, exactly once, and no row is lost or repeated.
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm

        from app.reporting import study_pdf
        from app.reporting.fonts import register_fonts

        register_fonts()
        real = study_pdf.summary_rows(study)[0]
        for count in range(60, 111):
            fake = [dict(real, rank=k + 1, name=f"Row{k + 1:03d}", note="") for k in range(count)]
            monkeypatch.setattr(study_pdf, "summary_rows", lambda s, fake=fake: fake)
            buf = io.BytesIO()
            SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                              topMargin=16 * mm, bottomMargin=18 * mm).build(
                study_pdf._summary_flowable(study))
            found = []
            pages = PdfReader(io.BytesIO(buf.getvalue())).pages
            for number, page in enumerate(pages):
                def visit(text, cm, tm, font, size, number=number):
                    if text.strip():
                        found.append((number, text.strip(), tm[5] * cm[3] + cm[5]))
                page.extract_text(visitor_text=visit)
            last_name = f"Row{count:03d}"
            last = [(p, y) for p, t, y in found if t == last_name]
            notes = [(p, y) for p, t, y in found if t.startswith("Indices are rounded")]
            assert len(pages) >= 2, count
            assert len(last) == 1 and len(notes) == 1, (count, last, notes)
            assert notes[0][0] == last[0][0], f"{count} rows: note on another page"
            assert notes[0][1] < last[0][1], f"{count} rows: note not under the table"
            names = [t for _, t, _ in found if re.fullmatch(r"Row\d{3}", t)]
            assert names == [f"Row{k + 1:03d}" for k in range(count)], count

    def test_status_colours_have_one_source(self):
        # Red and green are written once (pdf_report); every markup and table
        # style takes them from there, so changing one changes them everywhere.
        from pathlib import Path

        from reportlab.lib import colors

        from app.reporting import pdf_report, study_pdf

        root = Path(pdf_report.__file__).parent
        for module in ("pdf_report.py", "study_pdf.py"):
            text = (root / module).read_text(encoding="utf-8")
            for hex_value in ("B00020", "2C7A2C"):
                lines = [line for line in text.splitlines() if hex_value in line.upper()]
                expected = 1 if module == "pdf_report.py" else 0
                assert len(lines) == expected, (module, hex_value, lines)
        assert pdf_report._LIMIT_RED == colors.HexColor(pdf_report.LIMIT_RED_HEX)
        assert pdf_report._OK_GREEN == colors.HexColor(pdf_report.OK_GREEN_HEX)
        assert {study_pdf._STATUS_COLOURS[s] for s in ("failed", "unstable", "not_capable")} == {
            pdf_report.LIMIT_RED_HEX}
        assert study_pdf._STATUS_COLOURS["capable"] == pdf_report.OK_GREEN_HEX

    def test_soft_hyphen_only_name_is_unnamed(self):
        s = run_study(_frame({"\u00ad": _normal(1, 10.0, 0.3, 100)}),
                      [CharacteristicSpec("\u00ad", lsl=8.0, usl=12.0)])
        story, data = _captured_story(s)
        assert _summary(story)._cellvalues[1][1] == UNNAMED
        assert f"1. {UNNAMED}" in " ".join(_pages(data))

    def test_large_n_end_to_end(self):
        s = run_study(_frame({"Big": _normal(3, 10.0, 0.3, 120_000)}),
                      [CharacteristicSpec("Big", lsl=8.0, usl=12.0)])
        story, data = _captured_story(s)
        row = _summary(story)._cellvalues[1]
        assert row[3] == "120000"
        assert "120000" in " ".join(_pages(data)[:2])

    @pytest.mark.parametrize("unit", ["mm/min", "N·mm", "µm/m", "kg/m³"])
    def test_common_units_are_not_cut(self, unit):
        s = run_study(_frame({"Bore": _normal(1, 10.0, 0.3, 100)}),
                      [CharacteristicSpec("Bore", lsl=8.0, usl=12.0, unit=unit)])
        story, _ = _captured_story(s)
        table = _summary(story)
        assert table._cellvalues[1][2] == unit
        assert sum(table._colWidths) <= _FRAME_WIDTH + 1e-6

    def test_notes_are_listed_under_the_table(self):
        values = _normal(5, 10.0, 0.3, 100)
        values[12] = None
        s = run_study(_frame({"G": values}), [CharacteristicSpec("G", lsl=8.0, usl=12.0)])
        story, data = _captured_story(s)
        assert len(_summary(story)._cellvalues[0]) == 11          # no narrow "Note" column
        assert "1. G: 1 incomplete subgroup left out" in " ".join(_pages(data))

    def test_unnamed_characteristic_gets_a_placeholder(self):
        s = run_study(_frame({"   ": _normal(1, 10.0, 0.3, 100)}),
                      [CharacteristicSpec("   ", lsl=8.0, usl=12.0)])
        story, data = _captured_story(s)
        assert _summary(story)._cellvalues[1][1] == UNNAMED
        text = " ".join(_pages(data))
        assert f"1. {UNNAMED}" in text

    def test_unknown_status_is_escaped(self, study):
        import dataclasses
        from types import SimpleNamespace

        i = next(i for i, r in enumerate(study.results) if r.bundle is not None)
        odd = dataclasses.replace(study.results[i],
                                  status=SimpleNamespace(value='<a href="http://z">odd</a>'))
        results = study.results[:i] + (odd,) + study.results[i + 1:]
        s2 = dataclasses.replace(study, results=results)
        data = build_study_pdf_bytes(s2)
        assert not _object_keys(PdfReader(io.BytesIO(data))) & FORBIDDEN_KEYS
        assert '<a href="http://z">odd</a>' in " ".join(_pages(data))


class TestListBudgets:
    def test_many_long_warnings_stay_short(self, study):
        warnings = [f"w{i} " + "x " * 50_000 for i in range(251)]
        data = build_study_pdf_bytes(study, warnings=warnings)
        text = " ".join(_pages(data))
        assert "more notes not listed" in text
        base = len(_pages(build_study_pdf_bytes(study)))
        assert len(PdfReader(io.BytesIO(data)).pages) <= base + 12

    def test_a_long_reason_is_printed_whole(self):
        reason = "Row 2: " + " ".join(f"word{i}" for i in range(500))        # about 4 000 characters
        assert 3_000 < len(reason) <= PARAGRAPH_TEXT_LIMIT
        s = run_study(_frame({"A": [1.0]}), [CharacteristicSpec("F", error=reason)])
        text = " ".join(_pages(build_study_pdf_bytes(s)))
        # the paragraph may run over a page break (the footer sits in between)
        words = re.findall(r"word\d+", text)
        assert words == [f"word{i}" for i in range(500)] and "truncated" not in text

    def test_many_failed_characteristics_with_long_reasons(self):
        specs = [CharacteristicSpec(f"F{i}", error="Row 2: " + "bad " * 20_000) for i in range(100)]
        s = run_study(_frame({"A": [1.0]}), specs)
        text = " ".join(_pages(build_study_pdf_bytes(s)))
        assert "more characteristics not listed" in text

    def test_exclusion_notes_are_capped_in_the_study(self):
        raw = _normal(4, 10.0, 0.3, 3000)
        for i in range(0, 3000, 2):
            raw[i] = f"text cell {i} " + "z" * 300
        s = run_study(_frame({"Bore": raw}), [CharacteristicSpec("Bore", lsl=8.0, usl=12.0,
                                                                   subgroup_size=1)])
        assert len(s.results[0].bundle.methodology.exclusion_notes) == 1500
        story, data = _captured_story(s)
        texts = [f.getPlainText() for f in story if hasattr(f, "getPlainText")]
        assert sum(t.startswith("• Row ") for t in texts) == STUDY_MAX_EXCLUSION_NOTES
        assert "… and 1,450 more excluded observation notes not listed" in " ".join(texts)
        assert len(PdfReader(io.BytesIO(data)).pages) < 40
