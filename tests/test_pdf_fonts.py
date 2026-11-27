"""Unicode font and safe text in the single-characteristic PDF report (Task 4).

The report embeds DejaVu Sans (bundled with matplotlib) instead of Helvetica,
so Turkish letters and signs such as σ, ≥ and − survive; text that may come
from the customer's file is cleaned, clipped and escaped before it reaches a
ReportLab Paragraph. Every check here builds the PDF and reads it back with
pypdf: the extracted text, the fonts on the page and the absence of links.
"""

from __future__ import annotations

import io
import re
from unittest import mock

import numpy as np
import pytest
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

from app.explain.derivations import capability_derivations
from app.reporting import fonts, pdf_report
from app.reporting.bundle import ExportMeta
from app.reporting.fonts import (
    FONT_BOLD,
    FONT_BOLD_OBLIQUE,
    FONT_OBLIQUE,
    FONT_REGULAR,
    register_fonts,
)
from app.reporting.pdf_report import (
    CELL_TEXT_LIMIT,
    PARAGRAPH_TEXT_LIMIT,
    build_pdf_bytes,
    cell_text,
    characteristic_story,
    clean_text,
    clip_text,
    fit_width,
    para_text,
)
from app.services.analysis import AnalysisRequest, ChartKind, make_spec, run_analysis
from app.services.data_loader import clean_column
from app.services.reporting import bundle_from_outcome
from app.spc.rules import RuleSet

UNICODE_TEXT = "ığşİçöüĞŞ σ ≥ −"
DEJAVU = {FONT_REGULAR, FONT_BOLD, FONT_OBLIQUE, FONT_BOLD_OBLIQUE}


def _analysis(unit, *, raw=None):
    raw = raw if raw is not None else list(np.round(np.random.RandomState(7).normal(10.0, 0.3, 60), 4))
    cleaning = clean_column(raw)
    spec, errors, _ = make_spec(usl=11.5, lsl=8.5, nominal=10.0, unit=unit)
    assert not errors
    request = AnalysisRequest(
        values=tuple(cleaning.values),
        original_indices=tuple(cleaning.used_indices),
        chart_kind=ChartKind.XBAR_R,
        subgroup_size=5,
        spec=spec,
        unit=unit,
    )
    outcome = run_analysis(request)
    assert outcome.ok, outcome.error
    return request, cleaning, outcome


def _bundle(name, unit="mm", **meta):
    request, cleaning, outcome = _analysis(unit)
    bundle = bundle_from_outcome(
        outcome,
        meta=ExportMeta(characteristic=name, unit=unit, **meta),
        values=request.values,
        cleaning=cleaning,
        chart_kind=request.chart_kind,
        rule_set=RuleSet.NELSON,
    )
    return bundle, outcome


def _pdf(name, unit="mm", **meta) -> bytes:
    bundle, outcome = _bundle(name, unit, **meta)
    return build_pdf_bytes(
        bundle,
        outcome.chart_models,
        derivations=capability_derivations(
            outcome.capability, outcome.within_estimator_used, outcome.within_detail
        ),
    )


def _text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return " ".join(page.extract_text() for page in reader.pages)


def _squash(text: str) -> str:
    """Without any whitespace: wrapped lines and split long words compare equal."""
    return re.sub(r"\s+", "", text)


def _page_fonts(page) -> set[str]:
    fonts_ = page["/Resources"].get("/Font") or {}
    return {str(f.get_object()["/BaseFont"]).split("+")[-1].lstrip("/") for f in fonts_.values()}


def _story(bundle, chart_models=None, **kwargs) -> list:
    captured: list[list] = []
    real = SimpleDocTemplate.build

    def capture(self, flowables, *a, **k):
        captured.append(list(flowables))
        return real(self, flowables, *a, **k)

    with mock.patch.object(SimpleDocTemplate, "build", capture):
        build_pdf_bytes(bundle, chart_models, **kwargs)
    return captured[0]


# ---------------------------------------------------------------------------
# Font registration
# ---------------------------------------------------------------------------
class TestRegisterFonts:
    def test_registers_four_faces_idempotently(self):
        register_fonts()
        register_fonts()
        for name in DEJAVU:
            assert pdfmetrics.getFont(name).face.name  # TTF face loaded
        assert pdfmetrics.getFont(FONT_REGULAR).face.filename.endswith("DejaVuSans.ttf")

    def test_missing_font_is_a_plain_runtime_error(self, monkeypatch, tmp_path):
        monkeypatch.setattr(fonts, "_registered", False)
        monkeypatch.setattr(fonts, "font_directory", lambda: str(tmp_path))
        with pytest.raises(RuntimeError, match="DejaVu Sans"):
            register_fonts()

    def test_font_directory_is_matplotlibs(self):
        import matplotlib

        assert fonts.font_directory().startswith(matplotlib.get_data_path())


# ---------------------------------------------------------------------------
# Unicode survives
# ---------------------------------------------------------------------------
class TestUnicodeText:
    def test_turkish_letters_and_signs_extract_verbatim(self):
        data = _pdf(UNICODE_TEXT, unit=UNICODE_TEXT, part_id=UNICODE_TEXT)
        text = _text(data)
        assert UNICODE_TEXT in text or _squash(UNICODE_TEXT) in _squash(text)
        # the unit is also part of plain-label rows ("Mean <unit>")
        assert _squash(f"Mean {UNICODE_TEXT}") in _squash(text)

    def test_every_page_uses_dejavu_only(self):
        reader = PdfReader(io.BytesIO(_pdf(UNICODE_TEXT)))
        for page in reader.pages:
            assert _page_fonts(page) <= DEJAVU, _page_fonts(page)

    def test_bold_markup_uses_the_bold_face(self):
        reader = PdfReader(io.BytesIO(_pdf("Bore")))
        for page in reader.pages:
            if "Executive summary" in page.extract_text():
                assert FONT_BOLD in _page_fonts(page)
                break
        else:
            pytest.fail("no page with the executive summary")

    def test_story_styles_name_dejavu_for_every_paragraph_and_cell(self):
        bundle, outcome = _bundle(UNICODE_TEXT)
        story = _story(bundle, outcome.chart_models)
        n_tables = 0

        def walk(item):
            nonlocal n_tables
            if isinstance(item, Paragraph):
                assert item.style.fontName in DEJAVU, item.style.name
            elif isinstance(item, Table):
                n_tables += 1
                for row in item._cellStyles:
                    for cs in row:
                        assert cs.fontname in DEJAVU
                for row in item._cellvalues:
                    for cell in row:
                        walk(cell)

        for f in story:
            walk(f)
        assert n_tables >= 5

    def test_msa_report_styles_keep_helvetica(self):
        # msa_pdf.py and nonnormal_report.py import these objects; they are not changed.
        assert pdf_report._BODY.fontName == "Helvetica"
        assert pdf_report._H1.fontName == "Helvetica-Bold"
        assert ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold") in pdf_report._TABLE_STYLE.getCommands()


# ---------------------------------------------------------------------------
# Untrusted text
# ---------------------------------------------------------------------------
class TestSafeText:
    def test_ordinary_text_is_unchanged(self):
        for s in ("Inside diameter", UNICODE_TEXT, "X̄–R", "Row 17: value 'abc' is not a number"):
            assert clean_text(s) == s
            assert cell_text(s) == s

    def test_line_breaks_tabs_and_controls_become_visible(self):
        assert clean_text("a\nb\r\nc\rd") == "a ↵ b ↵ c ↵ d"
        assert clean_text("a\tb") == "a ⇥ b"
        assert clean_text("a\x00b\x1bc\x7f") == "a[U+0000]b[U+001B]c[U+007F]"
        assert clean_text("abc‮def") == "abc[U+202E]def"
        assert clean_text("x\ud800y") == "x�y"
        assert clean_text(None) == ""

    def test_clip_marks_the_cut(self):
        assert clip_text("abc", 3) == "abc"
        clipped = clip_text("a" * 10, 4)
        assert clipped.startswith("aaaa … [truncated, 6 more characters]")

    def test_paragraph_text_is_escaped_after_clipping(self):
        assert para_text('<b>&"') == "&lt;b&gt;&amp;\""
        # an entity is never cut in half: clipping happens first
        assert para_text("&" * 5, 3).startswith("&amp;&amp;&amp; …")

    def test_fit_width(self):
        register_fonts()
        assert fit_width("short", 200) == "short"
        long = fit_width("W" * 300, 50)
        assert long.endswith("…") and pdfmetrics.stringWidth(long, FONT_REGULAR, 8) <= 50

    def test_markup_in_a_name_is_printed_not_obeyed(self):
        name = 'Ø12 <H7> & "Çap"'
        text = _text(_pdf(name, part_id=name))
        assert _squash(name) in _squash(text)

    def test_chart_label_with_dollar_signs_does_not_break_matplotlib(self):
        unit = r"$\frac{"  # unbalanced mathtext
        data = _pdf("Bore", unit=unit)
        assert data[:5] == b"%PDF-"
        assert _squash(unit) in _squash(_text(data))


class TestCharacteristicStory:
    def test_appendix_can_be_left_out(self):
        bundle, outcome = _bundle("Bore")
        register_fonts()
        with_appendix = characteristic_story(bundle, outcome.chart_models)
        without = characteristic_story(bundle, outcome.chart_models, include_appendix=False)
        texts = lambda story: [f.getPlainText() for f in story if isinstance(f, Paragraph)]
        assert "7. Technical Appendix" in texts(with_appendix)
        assert "7. Technical Appendix" not in texts(without)
        assert "1. Data & Methodology" in texts(without)

    def test_long_unit_and_note_fit_the_page(self):
        long = "W" * 100_000
        data = _pdf("Bore", unit=long, notes=long + "\n" * 50)
        text = _text(data)
        assert "truncated" in text
        assert len(PdfReader(io.BytesIO(data)).pages) < 40
        assert CELL_TEXT_LIMIT < PARAGRAPH_TEXT_LIMIT
