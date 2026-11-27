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

    def test_damaged_font_names_the_file(self, monkeypatch, tmp_path):
        for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf",
                     "DejaVuSans-BoldOblique.ttf"):
            (tmp_path / name).write_bytes(b"not a font")
        monkeypatch.setattr(fonts, "_registered", False)
        monkeypatch.setattr(fonts, "font_directory", lambda: str(tmp_path))
        with pytest.raises(RuntimeError, match=r"DejaVuSans\.ttf could not be read"):
            register_fonts()

    def test_fit_width_registers_the_fonts_itself(self, monkeypatch):
        monkeypatch.setattr(fonts, "_registered", False)
        assert fit_width("short", 200) == "short"
        assert fonts._registered

    def test_concurrent_registration(self, monkeypatch):
        import threading

        monkeypatch.setattr(fonts, "_registered", False)
        import reportlab.pdfbase.ttfonts as ttfonts

        calls = []
        real = ttfonts.TTFont
        monkeypatch.setattr(ttfonts, "TTFont", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
        errors = []

        def run():
            try:
                register_fonts()
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors and len(calls) == 4   # four faces, loaded once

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

    def test_inline_markup_picks_the_family_faces(self):
        # <i> inside a regular-face paragraph ("Question answered: <i>...</i>") only
        # reaches DejaVuSans-Oblique through the registered family (B8); no style
        # names the oblique face directly.
        reader = PdfReader(io.BytesIO(_pdf("Bore")))
        for page in reader.pages:
            if "Question answered" in page.extract_text():
                assert FONT_OBLIQUE in _page_fonts(page)
                break
        else:
            pytest.fail("no page with the capability section")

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

    def test_format_characters_and_missing_glyphs_become_visible(self):
        assert clean_text("a\ufeffb") == "a[U+FEFF]b"           # BOM
        assert clean_text("a\u200bb\u2060c") == "a[U+200B]b[U+2060]c"
        assert clean_text("soft\u00adhyphen") == "softhyphen"  # dropped (decision 4)
        assert clean_text("\u76f4\u5f84 \U0001f527") == "[U+76F4][U+5F84] [U+1F527]"
        for s in ("ığşİçöüĞŞ", "σ ≥ − ≤ × ² ⁶ Φ", "X̄–R — é ß Ø µ", "↵ ⇥ …"):
            assert clean_text(s) == s

    def test_soft_hyphen_is_dropped(self):
        assert clean_text("Bore\u00addiameter") == "Borediameter"
        assert clean_text("a\u00ad\u200bb") == "a[U+200B]b"

    def test_bom_does_not_hide_text_from_extraction(self):
        text = _text(_pdf("ab\ufeffcd"))
        assert "ab[U+FEFF]cd" in text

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

    @pytest.mark.parametrize("unit", [r"$\frac{$", "$a$", r"$x$ $\frac{ $$"])
    def test_dollar_signs_in_the_unit_are_not_mathtext(self, unit):
        # Two "$" switch matplotlib into mathtext: "$\frac{$" would fail to parse
        # and "$a$" would draw an italic a. The label handed to matplotlib has
        # every "$" escaped.
        labels = []
        real = pdf_report.chart_render.render_chart

        def spy(model, *a, **k):
            labels.extend([model.title, model.x_label, model.y_label])
            return real(model, *a, **k)

        with mock.patch.object(pdf_report.chart_render, "render_chart", spy):
            data = _pdf(f"Bore {unit}", unit=unit)
        assert data[:5] == b"%PDF-"
        assert any(r"\$" in label for label in labels)
        assert all(re.search(r"(?<!\\)\$", label) is None for label in labels)
        text = _squash(_text(data))
        assert _squash(f"Bore {unit}") in text and _squash(f"Mean {unit}") in text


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

    def test_single_report_lists_every_exclusion_note(self):
        raw = list(np.round(np.random.RandomState(3).normal(10.0, 0.3, 400), 4))
        for i in range(0, 400, 3):
            raw[i] = f"bad{i}"
        request, cleaning, outcome = _analysis("mm", raw=raw)
        bundle = bundle_from_outcome(
            outcome, meta=ExportMeta(characteristic="Bore", unit="mm"), values=request.values,
            cleaning=cleaning, chart_kind=request.chart_kind, rule_set=RuleSet.NELSON)
        n_notes = len(bundle.methodology.exclusion_notes)
        assert n_notes > 100
        register_fonts()
        story = characteristic_story(bundle)
        bullets = [f for f in story if isinstance(f, Paragraph) and f.getPlainText().startswith("• Row ")]
        assert len(bullets) == n_notes
        capped = characteristic_story(bundle, max_exclusion_notes=10)
        texts = [f.getPlainText() for f in capped if isinstance(f, Paragraph)]
        assert sum(t.startswith("• Row ") for t in texts) == 10
        assert f"… and {n_notes - 10:,} more excluded observation notes not listed" in " ".join(texts)


# ---------------------------------------------------------------------------
# "Affected obs." lists of the violations table
# ---------------------------------------------------------------------------
#: sha256 of the story text (``story_text`` form, "Report generated" masked) of the
#: 600-reading shift report built with the code at b2ebf8d (before Task 4), by
#: D:/Belgeler/DFMLens-SPC-Gece/spc/sdd/tmp/t4f_oldstory.py. Its longest list
#: has 166 indices (828 characters).
STORY_600_B2EBF8D = "43ac86ee66ade611001c35ddc3d9711717acf7ccec0bb94ecf76e627b871c9e1"
_CUT = re.compile(r"^(\d+(?:, \d+)*) … \(\+([\d,]+) more\)$")


def _shift_bundle(n: int, *, sd: float = 0.2, shift: float = 0.8, seed: int = 5,
                  offset: int = 0, rule_set: RuleSet = RuleSet.NELSON):
    """I-MR data with a lasting shift half way; ``offset`` is added to the row numbers."""
    rng = np.random.RandomState(seed)
    half = n // 2
    raw = list(np.round(np.r_[rng.normal(10, sd, half), rng.normal(10 + shift, sd, n - half)], 4))
    cleaning = clean_column(raw)
    spec, _, _ = make_spec(usl=11.5, lsl=8.5, nominal=10.0, unit="mm")
    request = AnalysisRequest(values=tuple(cleaning.values),
                              original_indices=tuple(i + offset for i in cleaning.used_indices),
                              chart_kind=ChartKind.IMR, subgroup_size=1, spec=spec, unit="mm",
                              rule_set=rule_set)
    outcome = run_analysis(request)
    bundle = bundle_from_outcome(outcome, meta=ExportMeta(characteristic="Bore", unit="mm", timestamp="t"),
                                 values=request.values, cleaning=cleaning, chart_kind=request.chart_kind,
                                 rule_set=rule_set)
    return bundle, outcome


def _story_lines(bundle, outcome) -> list[str]:
    from tests.golden_scenarios import _flowable_lines

    lines = _flowable_lines(_story(bundle, outcome.chart_models))
    return [("Report generated | <timestamp>" if ln.startswith("Report generated | ") else ln)
            for ln in lines]


def _obs_cells(bundle, outcome) -> list[tuple[tuple[int, ...], str]]:
    """(indices, printed text) of every "Affected obs." cell."""
    story = _story(bundle, outcome.chart_models)
    table = next(f for f in story if isinstance(f, Table) and f._cellvalues[0][0] == "Rule ID")

    def plain(cell):
        while isinstance(cell, (list, tuple)):   # cells are wrapped in lists after a build
            cell = cell[0]
        return cell.getPlainText()

    cells = [plain(row[4]) for row in table._cellvalues[1:]]
    return list(zip((tuple(v.indices) for v in bundle.violations), cells))


def _violations_table(bundle, outcome) -> Table:
    story = _story(bundle, outcome.chart_models)
    return next(f for f in story if isinstance(f, Table) and f._cellvalues[0][0] == "Rule ID")


def _first(cell):
    while isinstance(cell, (list, tuple)):
        cell = cell[0]
    return cell


class TestViolationsTableLayout:
    def test_every_cell_stays_in_its_column(self):
        from app.spc.rules import Direction

        # RuleSet.ALL: Western Electric and Nelson violations, both directions.
        bundle, outcome = _shift_bundle(600, rule_set=RuleSet.ALL)
        table = _violations_table(bundle, outcome)
        widths = table._colWidths
        assert sum(widths) <= pdf_report._FRAME_WIDTH
        seen_sets = set()
        for r, row in enumerate(table._cellvalues):
            for c, cell in enumerate(row):
                st = table._cellStyles[r][c]
                room = widths[c] - st.leftPadding - st.rightPadding
                cell = _first(cell)
                if isinstance(cell, str):
                    assert pdfmetrics.stringWidth(cell, st.fontname, st.fontsize) <= room, (r, c, cell)
                    if c == 2:
                        seen_sets.add(cell)
                else:  # wrapped Paragraph: its longest unbreakable word fits
                    assert cell.minWidth() <= room, (r, c, cell.getPlainText()[:40])
        assert "western_electric" in seen_sets
        # every value these plain columns can hold, in the body style of the table
        body = table._cellStyles[1][2]
        for c, values in ((2, [v.value for v in RuleSet]), (3, [d.value for d in Direction])):
            room = widths[c] - body.leftPadding - body.rightPadding
            for v in values:
                assert pdfmetrics.stringWidth(v, body.fontname, body.fontsize) <= room, v
        # the longest rule name and explanation of this report wrap inside their columns
        longest = max((v.explanation for v in bundle.violations), key=len)
        assert pdf_report._p(pdf_report.para_text(longest), pdf_report._U_CELL).minWidth() <= \
            widths[5] - body.leftPadding - body.rightPadding


class TestAffectedObservations:
    def test_600_readings_print_as_before_task_4(self):
        import hashlib
        import json

        bundle, outcome = _shift_bundle(600)
        lines = _story_lines(bundle, outcome)
        assert "truncated" not in " ".join(lines) and " more)" not in " ".join(lines)
        digest = hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode("utf-8")).hexdigest()
        assert digest == STORY_600_B2EBF8D

    @pytest.mark.parametrize("offset", [0, 10_000])
    def test_long_lists_are_cut_between_indices(self, offset):
        # sd 0.05 and a large shift: one run of 1 000 points above the centre line;
        # with the offset the row numbers have five digits (10 000-11 999).
        n = 2_000
        bundle, outcome = _shift_bundle(n, sd=0.05, shift=1.0, offset=offset)
        cells = _obs_cells(bundle, outcome)                   # builds the PDF: no LayoutError
        n_cut = 0
        for indices, text in cells:
            m = _CUT.match(text)
            if m is None:
                assert text == ", ".join(str(i) for i in indices)
                continue
            n_cut += 1
            shown = [int(x) for x in m.group(1).split(", ")]
            assert shown == list(indices[: len(shown)])       # whole indices, from the start
            assert int(m.group(2).replace(",", "")) == len(indices) - len(shown)
            assert len(shown) >= 50
        assert n_cut >= 1
        if offset:
            assert min(min(ix) for ix, _ in cells) >= 10_000

    def test_cut_list_fits_the_cell_height(self):
        register_fonts()
        cell = pdf_report._index_cell(list(range(10_000, 30_000)), pdf_report._INDEX_COLUMN_WIDTH - 10)
        width = pdf_report._INDEX_COLUMN_WIDTH - 10
        assert cell.wrap(width, 1e9)[1] <= pdf_report.MAX_CELL_HEIGHT
        m = _CUT.match(cell.getPlainText())
        assert m and int(m.group(2).replace(",", "")) == 20_000 - len(m.group(1).split(", "))
