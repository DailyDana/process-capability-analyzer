"""Professional PDF report via ReportLab (M7).

Consumes an :class:`~app.reporting.bundle.AnalysisBundle` and (optionally) the
M4 :class:`~app.charts.model.ChartPairModel`. Charts are rendered through the
EXISTING M4 renderer (``app.charts.render``) and embedded as PNG at their native
aspect ratio — there is no second chart implementation and NO statistic is
recalculated here.

Report structure (per the M7 specification):

  Cover / Executive summary
  1. Data & Methodology
  2. Descriptive Statistics
  3. SPC Analysis (embedded M4 charts + violations table)
  4. Capability & Performance (within vs overall, strictly separated)
  5. Statistical Conclusions   (verbatim M5 objects)
  6. Engineering Recommendations (verbatim M5 objects, visually separate)
  7. Technical Appendix (references the controlled methodology document)
"""

from __future__ import annotations

import dataclasses
import io
import unicodedata
from datetime import datetime, timezone
from typing import Optional, Sequence
from xml.sax.saxutils import escape as _xml_escape

from matplotlib.ticker import ScalarFormatter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    HRFlowable,
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.charts import render as chart_render
from app.charts.model import ChartModel, ChartPairModel
from app.explain.derivations import Derivation, ascii_rows
from app.i18n import DEFAULT_LANG, check_lang, fmt_pct, fmt_spec, has_key, t
from app.i18n.source_text import localize_source_text
from app.reporting.bundle import AnalysisBundle
from app.reporting.fonts import (
    FONT_BOLD,
    FONT_BOLD_OBLIQUE,
    FONT_OBLIQUE,
    FONT_REGULAR,
    register_fonts,
)

__all__ = [
    "build_pdf_bytes",
    "characteristic_story",
    "write_pdf",
    "NA",
    "PARAGRAPH_TEXT_LIMIT",
    "HEADING_TEXT_LIMIT",
    "CELL_TEXT_LIMIT",
    "CHART_LABEL_LIMIT",
    "clean_text",
    "clip_text",
    "para_text",
    "cell_text",
    "fit_width",
    "budgeted",
    "MAX_CELL_HEIGHT",
    "LIST_TEXT_BUDGET",
]

NA = "n/a"

# ---------------------------------------------------------------------------
# Untrusted text
# ---------------------------------------------------------------------------
# Names, units, file names, notes and messages can come from the customer's
# file. ReportLab's Paragraph reads its own markup (<b>, <font>, <a href>,
# <img src>, <para>, entities), so such text is cleaned, clipped and escaped
# before it reaches a Paragraph; plain table cells (drawn verbatim) are cleaned
# and clipped but not escaped. Ordinary text passes through unchanged.

#: Longest untrusted text in a body paragraph (a paragraph may run over pages).
PARAGRAPH_TEXT_LIMIT = 4000
#: Longest untrusted text in a heading.
HEADING_TEXT_LIMIT = 200
#: Longest untrusted text in a Paragraph inside a table cell. A table row cannot
#: be split over pages; 500 characters of the widest glyph in the narrowest
#: wrapped column of these reports stay well under one page.
CELL_TEXT_LIMIT = 500
#: Longest text handed to matplotlib for a chart title or axis label.
CHART_LABEL_LIMIT = 80
#: Tallest a wrapped table cell may grow (points). The frame of an A4 page with
#: these margins is about 740 pt high; the rest is left for the repeated header
#: row and the cell padding.
MAX_CELL_HEIGHT = 600.0
#: Characters a list of notes may use in total before the rest is only counted.
LIST_TEXT_BUDGET = 20_000

_LINE_BREAK = " ↵ "
_TAB = " ⇥ "
_LINE_BREAKS = ("\r\n", "\r", "\n", "\x85", " ", " ", "\x0b", "\x0c")
_glyphs: Optional[frozenset] = None


def _glyph_set() -> frozenset:
    """Code points that all four registered DejaVu faces can draw."""
    global _glyphs
    if _glyphs is None:
        from reportlab.pdfbase import pdfmetrics

        register_fonts()
        faces = [set(pdfmetrics.getFont(name).face.charToGlyph)
                 for name in (FONT_REGULAR, FONT_BOLD, FONT_OBLIQUE, FONT_BOLD_OBLIQUE)]
        _glyphs = frozenset(set.intersection(*faces))
    return _glyphs


def clean_text(value: object) -> str:
    """``str(value)`` made safe to draw: identity for ordinary text.

    Line breaks become `` ↵ ``, tabs `` ⇥ ``; a soft hyphen is dropped. Control and format characters
    (Unicode categories Cc and Cf: bidirectional controls such as U+202E,
    zero-width space, BOM) and characters the report font has no
    glyph for (CJK, emoji) become a visible ``[U+XXXX]``; an unpaired
    surrogate becomes U+FFFD.
    """
    text = "" if value is None else str(value)
    if text.isascii() and text.isprintable():
        return text  # fast path: nothing to change
    for br in _LINE_BREAKS:
        text = text.replace(br, _LINE_BREAK)
    text = text.replace("\t", _TAB)
    glyphs = _glyph_set()
    out = []
    for ch in text:
        cp = ord(ch)
        if cp == 0xAD:
            continue  # soft hyphen (e.g. pasted from Word): dropped, it is only a break hint
        if 0xD800 <= cp <= 0xDFFF:
            out.append("�")
        elif unicodedata.category(ch) in ("Cc", "Cf") or (cp > 0x7E and cp not in glyphs):
            out.append(f"[U+{cp:04X}]")
        else:
            out.append(ch)
    return "".join(out)


def clip_text(text: str, limit: int, lang: str = DEFAULT_LANG) -> str:
    """``text`` cut to ``limit`` characters, with a visible mark (in ``lang``) when it was cut."""
    if len(text) <= limit:
        return text
    return text[:limit] + t("pdf.truncated", lang, n=_count(len(text) - limit, lang))


def para_text(value: object, limit: int = PARAGRAPH_TEXT_LIMIT, lang: str = DEFAULT_LANG) -> str:
    """Untrusted text for a Paragraph: cleaned, clipped, then XML-escaped."""
    return _xml_escape(clip_text(clean_text(value), limit, lang))


def cell_text(value: object, limit: int = CELL_TEXT_LIMIT, lang: str = DEFAULT_LANG) -> str:
    """Untrusted text for a plain table cell: cleaned and clipped, not escaped."""
    return clip_text(clean_text(value), limit, lang)


def fit_width(text: str, width: float, font: str = FONT_REGULAR, size: float = 8) -> str:
    """Plain (non-wrapping) text cut with ``…`` so that it fits ``width`` points.

    Registers the fonts when needed. Identity when the text fits.
    """
    register_fonts()
    text = clip_text(clean_text(text), CELL_TEXT_LIMIT)
    if stringWidth(text, font, size) <= width:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:  # longest prefix that fits together with the ellipsis
        mid = (lo + hi + 1) // 2
        if stringWidth(text[:mid] + ell, font, size) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell


def budgeted(items: Sequence[object], max_items: int, max_chars: int = LIST_TEXT_BUDGET,
             per_item: int = PARAGRAPH_TEXT_LIMIT, lang: str = DEFAULT_LANG) -> tuple[list[str], int]:
    """The leading items of a list within both budgets, cleaned and clipped; and how many are left.

    Each item is clipped to ``per_item`` characters. Items are taken while
    fewer than ``max_items`` are taken and their total length stays within
    ``max_chars`` (the first item is always taken).
    """
    shown: list[str] = []
    used = 0
    for item in items:
        if len(shown) >= max_items:
            break
        text = cell_text(item, per_item, lang)
        if shown and used + len(text) > max_chars:
            break
        shown.append(text)
        used += len(text)
    return shown, len(items) - len(shown)


def _chart_label(text: str) -> str:
    """Chart title/axis label for matplotlib: cleaned, clipped, ``$`` not read as math."""
    return cell_text(text, CHART_LABEL_LIMIT).replace("$", r"\$")


# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
_BRAND = colors.HexColor("#1F3B6F")
#: Status colours, the one place they are written: red for a limit, an unstable
#: process or a failure, green for a good result (markup and table styles use these).
LIMIT_RED_HEX = "#B00020"
OK_GREEN_HEX = "#2C7A2C"
_LIMIT_RED = colors.HexColor(LIMIT_RED_HEX)
_OK_GREEN = colors.HexColor(OK_GREEN_HEX)

# The Helvetica objects below are imported by the MSA reports (msa_pdf.py,
# nonnormal_report.py) and stay as they are. This module's own sections use
# the DejaVu (Unicode) objects defined after them.
_styles = getSampleStyleSheet()
_H1 = ParagraphStyle("H1x", parent=_styles["Heading1"], textColor=_BRAND, spaceBefore=14)
_H2 = ParagraphStyle("H2x", parent=_styles["Heading2"], textColor=_BRAND, spaceBefore=10)
_BODY = ParagraphStyle("Bodyx", parent=_styles["BodyText"], alignment=TA_LEFT, leading=13)
_SMALL = ParagraphStyle("Smallx", parent=_styles["BodyText"], fontSize=8, leading=10,
                        textColor=colors.HexColor("#444444"))
_CELL = ParagraphStyle("Cellx", parent=_styles["BodyText"], fontSize=8, leading=10)

_TABLE_STYLE = TableStyle([
    ("BACKGROUND", (0, 0), (-1, 0), _BRAND),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("FONTSIZE", (0, 0), (-1, -1), 8),
    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B9C2D0")),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5FB")]),
    ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ("TOPPADDING", (0, 0), (-1, -1), 3),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
])

# Unicode (DejaVu Sans) styles for the capability and study reports. Building
# a report calls register_fonts() before any of them is used.
_U_TITLE = ParagraphStyle("UTitle", parent=_styles["Title"], fontName=FONT_BOLD, textColor=_BRAND)
_U_SUB = ParagraphStyle("USub", parent=_styles["Heading2"], fontName=FONT_BOLD,
                        textColor=colors.HexColor("#444444"))
_U_H1 = ParagraphStyle("UH1", parent=_H1, fontName=FONT_BOLD)
_U_H2 = ParagraphStyle("UH2", parent=_H2, fontName=FONT_BOLD)
_U_BODY = ParagraphStyle("UBody", parent=_BODY, fontName=FONT_REGULAR)
_U_SMALL = ParagraphStyle("USmall", parent=_SMALL, fontName=FONT_REGULAR)
_U_CELL = ParagraphStyle("UCell", parent=_CELL, fontName=FONT_REGULAR)

#: Table style with the font named for every cell (body regular, header bold).
_U_TABLE_STYLE = TableStyle(
    [("FONTNAME", (0, 0), (-1, -1), FONT_REGULAR)]
    + [cmd for cmd in _TABLE_STYLE.getCommands() if cmd[0] != "FONTNAME"]
    + [("FONTNAME", (0, 0), (-1, 0), FONT_BOLD)]
)


def _comma(lang: str) -> bool:
    """Whether ``lang`` writes the decimal comma (and the thousands point)."""
    return check_lang(lang) != DEFAULT_LANG


def _marks(text: str, lang: str) -> str:
    """Number text in English marks (``1,234.5``) in ``lang``'s marks (``1.234,5``)."""
    return text.translate({ord(","): ".", ord("."): ","}) if _comma(lang) else text


def _num(x: Optional[float], decimals: int = 4, lang: str = DEFAULT_LANG) -> str:
    """Display formatting; sentinels readable; missing -> NA. Display-only.

    English: ``1,234.5678``; Turkish: ``1.234,5678``; missing is the
    catalogue's "n/a" (``—`` in Turkish).
    """
    if x is None:
        return t("term.na", lang)
    try:
        fx = float(x)
    except (TypeError, ValueError):
        return t("term.na", lang)
    if fx != fx:
        return "NaN"
    if fx == float("inf"):
        return "+inf"
    if fx == float("-inf"):
        return "-inf"
    return _marks(f"{fx:,.{decimals}f}", lang)


def _count(n: int, lang: str = DEFAULT_LANG) -> str:
    """A count with the thousands separator of ``lang`` (``1,234`` / ``1.234``)."""
    return _marks(f"{n:,}", lang)


def _enum_text(prefix: str, value: object, lang: str) -> str:
    """The catalogue text of an enum value (``<prefix>.<value>``); the value itself when none."""
    raw = str(getattr(value, "value", value))
    key = f"{prefix}.{raw}"
    return t(key, lang) if has_key(key) else raw


def _source(text: object, lang: str) -> str:
    """A free text of a calculation layer in ``lang`` (unchanged in English or when unknown)."""
    return localize_source_text(str(text), lang)[0]


def _p(text: str, style: ParagraphStyle = _U_BODY) -> Paragraph:
    """A Paragraph of trusted markup; untrusted parts must go through :func:`para_text`."""
    return Paragraph(text, style)


def _kv_table(rows: list[tuple[str, object]], col_widths=(55 * mm, 105 * mm),
              lang: str = DEFAULT_LANG) -> Table:
    """Field/value table. Both columns wrap; labels and values are treated as untrusted
    (a label can carry the measurement unit)."""
    data = [[t("pdf.kv.field", lang), t("pdf.kv.value", lang)]] + [
        [_p(para_text(k, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
         _p(para_text(v, CELL_TEXT_LIMIT, lang=lang), _U_CELL)]
        for k, v in rows
    ]
    table = Table(data, colWidths=list(col_widths), repeatRows=1)
    table.setStyle(_U_TABLE_STYLE)
    return table


def _chart_image(fig, max_width_mm: float = 170.0) -> Image:
    """Embed a matplotlib figure as a PNG Image at its NATIVE aspect ratio.

    The PNG comes from the existing M4 exporter at 200 dpi (print-readable).
    Width is fitted to the printable area; height follows the true pixel aspect
    ratio so the chart is never stretched or distorted.
    """
    png = chart_render.figure_to_png_bytes(fig, dpi=200)
    reader = ImageReader(io.BytesIO(png))
    px_w, px_h = reader.getSize()
    width = max_width_mm * mm
    height = width * (px_h / px_w)
    return Image(io.BytesIO(png), width=width, height=height)


# ---------------------------------------------------------------------------
# Section builders (each consumes bundle fields verbatim)
# ---------------------------------------------------------------------------
def _cover(story: list, bundle: AnalysisBundle, lang: str = DEFAULT_LANG) -> None:
    meta = bundle.meta
    cap = bundle.capability
    interp = bundle.interpretation

    story.append(Spacer(1, 8 * mm))
    story.append(_p(t("pdf.cover.title", lang), _U_TITLE))
    subtitle_bits = [b for b in (meta.characteristic, meta.part_id) if b]
    if subtitle_bits:
        story.append(_p(" — ".join(para_text(b, HEADING_TEXT_LIMIT, lang=lang) for b in subtitle_bits),
                        _U_SUB))
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", color=_BRAND, thickness=1.2))
    story.append(Spacer(1, 4 * mm))

    stable_txt = t(
        "pdf.cover.stab.not_assessed" if cap.stability is None
        else ("pdf.cover.stab.stable" if cap.stability.is_stable else "pdf.cover.stab.unstable"),
        lang,
    )
    cpk = cap.capability.cpk if cap.capability else None
    rows: list[tuple[str, object]] = [
        (t("pdf.cover.generated", lang), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        (t("pdf.cover.sample_size", lang), cap.n_observations),
        (t("pdf.cover.stability", lang), stable_txt),
        (t("pdf.cover.cpk", lang), _num(cpk, 3, lang)),
        (t("pdf.cover.ppk", lang), _num(cap.performance.cpk, 3, lang)),
    ]
    rows = meta.as_rows(lang) + rows
    story.append(_kv_table(rows, lang=lang))
    story.append(Spacer(1, 5 * mm))

    story.append(_p(f"<b>{t('pdf.cover.executive_summary', lang)}</b>", _U_H2))
    # Headline comes verbatim from the deterministic M5 engine.
    story.append(_p(para_text(interp.headline, lang=lang), _U_BODY))
    if cap.stability is not None and not cap.stability.is_stable:
        story.append(Spacer(1, 2 * mm))
        story.append(_p(t("pdf.cover.stability_caution", lang, red=LIMIT_RED_HEX), _U_BODY))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(t(
        "pdf.cover.severity", lang,
        severity=para_text(_enum_text("severity_upper", interp.max_severity, lang), lang=lang),
    ), _U_SMALL))


def _methodology(story: list, bundle: AnalysisBundle, max_notes: Optional[int] = None,
                 lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.meth.h", lang), _U_H1))
    cap = bundle.capability
    spec = cap.spec

    rows: list[tuple[str, object]] = []
    if bundle.methodology is not None:
        rows.extend(bundle.methodology.as_rows(lang))
    else:
        rows.append((t("pdf.meth.observations", lang), cap.n_observations))
        if cap.n_subgroups is not None:
            rows.append((t("pdf.meth.n_subgroups", lang), cap.n_subgroups))

    rows.extend([
        ("USL", _num(spec.usl, lang=lang)),
        ("LSL", _num(spec.lsl, lang=lang)),
        (t("pdf.meth.nominal", lang), _num(spec.nominal, lang=lang)),
        (t("pdf.meth.unit", lang), spec.unit or t("term.na", lang)),
        (t("pdf.meth.spec_type", lang),
         t("pdf.meth.two_sided" if spec.is_two_sided else "pdf.meth.one_sided", lang)),
    ])
    story.append(_kv_table(rows, lang=lang))

    if bundle.methodology is not None and bundle.methodology.exclusion_notes:
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<b>{t('pdf.meth.excluded_h', lang)}</b>", _U_H2))
        notes = bundle.methodology.exclusion_notes
        if max_notes is None:
            for note in notes:
                story.append(_p(f"• {para_text(note, lang=lang)}", _U_SMALL))
        else:
            shown, hidden = budgeted(notes, max_notes, lang=lang)
            for note in shown:
                story.append(_p(f"• {_xml_escape(note)}", _U_SMALL))
            if hidden:
                story.append(_p(t("pdf.meth.excluded_more", lang, hidden=_count(hidden, lang)),
                                _U_SMALL))


def _descriptive(story: list, bundle: AnalysisBundle, lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.desc.h", lang), _U_H1))
    d = bundle.descriptive
    if d is None:
        story.append(_p(t("pdf.desc.none", lang), _U_BODY))
        return
    unit = bundle.meta.unit or ""
    u = f" {unit}" if unit else ""
    rows = [
        ("N", d.n),
        (f"{t('pdf.desc.mean', lang)}{u}", _num(d.mean, lang=lang)),
        (f"{t('pdf.desc.median', lang)}{u}", _num(d.median, lang=lang)),
        (f"{t('pdf.desc.std', lang)}{u}", _num(d.std_dev, lang=lang)),
        (t("pdf.desc.variance", lang), _num(d.variance, lang=lang)),
        (f"{t('pdf.desc.min', lang)}{u}", _num(d.minimum, lang=lang)),
        (f"{t('pdf.desc.max', lang)}{u}", _num(d.maximum, lang=lang)),
        (f"{t('pdf.desc.range', lang)}{u}", _num(d.value_range, lang=lang)),
    ]
    story.append(_kv_table(rows, lang=lang))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(t("pdf.desc.note", lang), _U_SMALL))


#: Width of the violations table's "Affected obs." column, and the table's cell padding.
_INDEX_COLUMN_WIDTH = 38 * mm
#: Width of the text frame (A4 with 18 mm side margins).
_FRAME_WIDTH = A4[0] - 36 * mm
_CELL_PADDING = 10.0


def _index_cell(indices: Sequence[int], width: float, lang: str = DEFAULT_LANG) -> Paragraph:
    """The "Affected obs." cell: every index while the cell fits, else cut between indices.

    When the whole list wraps within :data:`MAX_CELL_HEIGHT` at ``width`` the
    text is exactly ``", ".join(indices)`` (as before). Otherwise the longest
    leading part that fits is shown, cut after a whole index and followed by
    ``… (+N more)``. Only as many indices as could possibly fit are joined.
    """
    register_fonts()
    style = _U_CELL
    n = len(indices)
    lines = int(MAX_CELL_HEIGHT // style.leading)
    per_line = max(1, int(width // stringWidth("0,", style.fontName, style.fontSize)))
    bound = min(n, lines * per_line + 1)   # more indices than this can never fit

    def fits(text: str) -> bool:
        return Paragraph(text, style).wrap(width, 1e9)[1] <= MAX_CELL_HEIGHT

    if bound == n:
        full = ", ".join(str(i) for i in indices)
        if fits(full):
            return Paragraph(full, style)

    def cut(k: int) -> str:
        return (", ".join(str(i) for i in indices[:k])
                + t("pdf.viol.more", lang, n=_count(n - k, lang)))

    lo, hi = 1, bound
    while lo < hi:  # most leading indices that still fit with the mark
        mid = (lo + hi + 1) // 2
        if fits(cut(mid)):
            lo = mid
        else:
            hi = mid - 1
    return Paragraph(cut(lo), style)


class _TickMarks(ScalarFormatter):
    """matplotlib's default tick formatter, with the number marks of ``lang``.

    The ticks, their decimals and the offset (``+1e4``) are chosen by
    :class:`ScalarFormatter` exactly as in English; only the decimal point of
    the labels and of the offset text becomes a comma.
    """

    def __init__(self, lang: str) -> None:
        super().__init__()
        self._lang = lang

    def __call__(self, x, pos=None) -> str:
        return _marks(super().__call__(x, pos), self._lang)

    def get_offset(self) -> str:
        return _marks(super().get_offset(), self._lang)


def _chart_for_lang(model: ChartModel, lang: str) -> tuple[ChartModel, Optional[dict]]:
    """The chart model with its title and axis labels in ``lang``, and the legend labels.

    English: the model as it is and no labels (the renderer's own English
    texts). Otherwise the title and axis labels come from the catalogue by
    chart type (the unit is kept) and the legend carries the limits with the
    language's decimal mark. Numbers are not touched.
    """
    if check_lang(lang) == DEFAULT_LANG:
        return model, None
    kind = model.chart_type.value
    x_key = "chart.x.subgroup" if kind in ("xbar_r", "xbar_s", "r", "s") else "chart.x.observation"
    y_label = t(f"chart.y.{kind}", lang)
    if model.unit:
        y_label = f"{y_label} ({model.unit})"
    localized = dataclasses.replace(
        model, title=t(f"chart.title.{kind}", lang), x_label=t(x_key, lang), y_label=y_label)
    labels = {
        "cl": f"CL = {fmt_spec(model.center_line, '.4g', lang)}",
        "ucl": f"UCL = {fmt_spec(model.ucl, '.4g', lang)}",
        "lcl": f"LCL = {fmt_spec(model.lcl, '.4g', lang)}",
        "in_control": t("chart.legend.in_control", lang),
        "beyond": t("chart.legend.beyond", lang),
        "rule": t("chart.legend.rule", lang),
    }
    return localized, labels


#: Rules that flag a single point beyond a control limit.
_BEYOND_RULES = ("WE1", "N1")


def _violation_text(violation, chart_models: Optional[ChartPairModel], lang: str) -> str:
    """The explanation of a rule violation in ``lang``, from its structured fields.

    The chart it belongs to (by the chart models' own violations), and for a
    point beyond a control limit its position, value and the limit it crosses
    (numbers as the rule layer writes them, ``.6g``, with the language's
    decimal mark); for the other rules the rule's fixed definition and the
    number of points. Without the chart models: the fixed definition only.
    """
    definition = t(f"rule.{violation.rule_id}.text", lang)
    model = None
    if chart_models is not None:
        for candidate in (chart_models.location, chart_models.dispersion):
            if any(v is violation for v in candidate.violations) or violation in candidate.violations:
                model = candidate
                break
    if model is None:
        return definition
    chart = t(f"chart.title.{model.chart_type.value}", lang)
    if violation.rule_id in _BEYOND_RULES and len(violation.indices) == 1:
        point = next((p for p in model.points if p.original_index == violation.indices[0]), None)
        upper = getattr(violation.direction, "value", violation.direction) == "upper"
        if point is not None:
            return t("rule.row.beyond_upper" if upper else "rule.row.beyond_lower", lang,
                     chart=chart, pos=point.original_index,
                     value=fmt_spec(point.value, ".6g", lang),
                     limit=fmt_spec(model.ucl if upper else model.lcl, ".6g", lang))
    return t("rule.row.other", lang, chart=chart, text=definition, n=len(violation.indices))


def _spc(story: list, bundle: AnalysisBundle,
         chart_models: Optional[ChartPairModel], lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.spc.h", lang), _U_H1))
    cap = bundle.capability

    if cap.stability is None:
        story.append(_p(t("pdf.spc.not_assessed", lang), _U_BODY))
    elif cap.stability.is_stable:
        story.append(_p(t("pdf.spc.stable", lang, green=OK_GREEN_HEX), _U_BODY))
    else:
        story.append(_p(t(
            "pdf.spc.unstable", lang, red=LIMIT_RED_HEX, n=cap.stability.n_violations,
            rules=para_text(', '.join(cap.stability.triggered_rule_ids), lang=lang),
        ), _U_BODY))

    if chart_models is not None:
        for source_model in (chart_models.location, chart_models.dispersion):
            model, labels = _chart_for_lang(source_model, lang)
            story.append(Spacer(1, 3 * mm))
            story.append(_p(f"<b>{para_text(model.title, HEADING_TEXT_LIMIT, lang=lang)}</b>", _U_H2))
            rows = [
                (t("pdf.spc.cl", lang), _num(model.center_line, lang=lang)),
                (t("pdf.spc.ucl", lang), _num(model.ucl, lang=lang)),
                (t("pdf.spc.lcl", lang), _num(model.lcl, lang=lang)),
                (t("pdf.spc.points", lang), len(model.points)),
                (t("pdf.spc.beyond", lang),
                 sum(1 for pt in model.points if pt.beyond_limits)),
            ]
            story.append(_kv_table(rows, lang=lang))
            story.append(Spacer(1, 2 * mm))
            # The axis label carries the unit: give matplotlib a safe copy.
            safe = dataclasses.replace(
                model, title=_chart_label(model.title), x_label=_chart_label(model.x_label),
                y_label=_chart_label(model.y_label))
            if labels is None:
                fig = chart_render.render_chart(safe)
            else:
                fig = chart_render.render_chart(safe, labels=labels)
                for ax in fig.axes:   # tick numbers with the decimal comma
                    ax.yaxis.set_major_formatter(_TickMarks(lang))
            try:
                story.append(_chart_image(fig))
            finally:
                import matplotlib.pyplot as plt
                plt.close(fig)

    story.append(Spacer(1, 3 * mm))
    story.append(_p(f"<b>{t('pdf.spc.violations_h', lang)}</b>", _U_H2))
    if not bundle.violations:
        story.append(_p(t("pdf.spc.no_violations", lang), _U_BODY))
    else:
        header = [t(f"pdf.viol.{k}", lang) for k in
                  ("rule_id", "rule_name", "rule_set", "direction", "affected", "explanation")]
        data: list[list] = [header]
        english = lang == DEFAULT_LANG
        for v in bundle.violations:
            # English shows the rule layer's own texts; another language the
            # rule's name by rule ID and an explanation rebuilt from the
            # violation and its chart (see _violation_text).
            known = has_key(f"rule.{v.rule_id}.name")
            name = v.rule_name if english or not known else t(f"rule.{v.rule_id}.name", lang)
            text = v.explanation if english or not known else _violation_text(v, chart_models, lang)
            data.append([
                cell_text(v.rule_id, lang=lang),
                _p(para_text(name, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
                cell_text(_enum_text("rule_set", v.rule_set, lang), lang=lang),
                cell_text(_enum_text("direction", v.direction, lang), lang=lang),
                _index_cell(v.indices, _INDEX_COLUMN_WIDTH - _CELL_PADDING, lang),
                _p(para_text(text, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
            ])
        t_ = Table(data,
                   colWidths=[15 * mm, 26 * mm, 27 * mm, 19 * mm, _INDEX_COLUMN_WIDTH, 45 * mm],
                   repeatRows=1)
        t_.setStyle(_U_TABLE_STYLE)
        story.append(t_)


def _capability(story: list, bundle: AnalysisBundle, lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.cap.h", lang), _U_H1))
    cap = bundle.capability

    if cap.stability is not None and not cap.stability.is_stable:
        story.append(_p(t("pdf.cap.important", lang, red=LIMIT_RED_HEX), _U_BODY))
        story.append(Spacer(1, 2 * mm))

    story.append(_p(f"<b>{t('pdf.cap.within_h', lang)}</b>", _U_H2))
    story.append(_p(t("pdf.cap.within_note", lang), _U_SMALL))
    if cap.capability is None:
        story.append(_p(t("pdf.cap.no_within", lang), _U_BODY))
    else:
        c = cap.capability
        rows = [
            (t("pdf.cap.sigma_within", lang), _num(cap.sigma_within, 6, lang)),
            ("Cp", _num(c.cp, 3, lang)),
            ("Cpk", _num(c.cpk, 3, lang)),
            ("Cpu", _num(c.cpu, 3, lang)),
            ("Cpl", _num(c.cpl, 3, lang)),
        ]
        if cap.sigma_level_within is not None:
            rows += [
                (t("pdf.cap.zbench_within", lang), _num(cap.sigma_level_within.z_bench, 3, lang)),
                (t("pdf.cap.dpmo_within", lang), _num(cap.sigma_level_within.dpmo, 1, lang)),
            ]
        story.append(_kv_table(rows, lang=lang))

    story.append(Spacer(1, 3 * mm))
    story.append(_p(f"<b>{t('pdf.cap.overall_h', lang)}</b>", _U_H2))
    story.append(_p(t("pdf.cap.overall_note", lang), _U_SMALL))
    p = cap.performance
    rows = [
        (t("pdf.cap.sigma_overall", lang), _num(cap.sigma_overall, 6, lang)),
        ("Pp", _num(p.cp, 3, lang)),
        ("Ppk", _num(p.cpk, 3, lang)),
        ("Ppu", _num(p.cpu, 3, lang)),
        ("Ppl", _num(p.cpl, 3, lang)),
        (t("pdf.cap.zbench_overall", lang), _num(cap.sigma_level_overall.z_bench, 3, lang)),
        (t("pdf.cap.dpmo_overall", lang), _num(cap.sigma_level_overall.dpmo, 1, lang)),
    ]
    story.append(_kv_table(rows, lang=lang))

    if cap.cpk_ci is not None:
        ci = cap.cpk_ci
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<b>{t('pdf.cap.ci_h', lang)}</b>", _U_H2))
        story.append(_p(t(
            "pdf.cap.ci", lang, conf=fmt_pct(ci.confidence, 0, lang),
            lower=_num(ci.lower, 3, lang), upper=_num(ci.upper, 3, lang),
        ), _U_BODY))
        for cav in ci.caveats:
            story.append(_p(f"• {para_text(_source(cav, lang), lang=lang)}", _U_SMALL))

    if cap.warnings:
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<b>{t('pdf.cap.warnings_h', lang)}</b>", _U_H2))
        sev_hex = {
            "critical": LIMIT_RED_HEX,
            "warning": "#B45F04",
            "notice": "#7F6000",
            "info": OK_GREEN_HEX,
        }
        for w in cap.warnings:
            hex_color = sev_hex.get(w.severity.value, "#000000")
            story.append(_p(
                f"<font color='{hex_color}'>"
                f"[{para_text(_enum_text('severity_upper', w.severity, lang), lang=lang)}] "
                f"<b>{para_text(w.code, lang=lang)}</b></font>"
                f" — {para_text(_source(w.message, lang), lang=lang)}",
                _U_SMALL))

    if cap.normality is not None:
        story.append(Spacer(1, 2 * mm))
        verdict = t({True: "pdf.norm.not_rejected", False: "pdf.norm.rejected",
                     None: "pdf.norm.untestable"}[cap.normality.normal], lang)
        story.append(_p(
            f"<b>{t('pdf.norm.label', lang)}</b> {verdict}"
            + (f" (Shapiro-Wilk p = {_num(cap.normality.shapiro_p, 4, lang)})"
               if cap.normality.shapiro_p is not None else "")
            + (f". {para_text(_source(cap.normality.note, lang), lang=lang)}"
               if cap.normality.note else ""),
            _U_SMALL))


def _conclusions(story: list, bundle: AnalysisBundle, lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.concl.h", lang), _U_H1))
    story.append(_p(t("pdf.concl.note", lang), _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    header = [t(f"pdf.concl.{k}", lang) for k in ("code", "topic", "severity", "text")]
    data: list[list] = [header]
    for c in bundle.interpretation.conclusions:
        data.append([
            _p(para_text(c.code, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
            cell_text(_enum_text("topic", c.topic, lang), lang=lang),
            cell_text(_enum_text("severity", c.severity, lang), lang=lang),
            _p(para_text(c.text, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
        ])
    t_ = Table(data, colWidths=[30 * mm, 26 * mm, 16 * mm, 98 * mm], repeatRows=1)
    t_.setStyle(_U_TABLE_STYLE)
    story.append(t_)


def _recommendations(story: list, bundle: AnalysisBundle, lang: str = DEFAULT_LANG) -> None:
    story.append(_p(t("pdf.rec.h", lang), _U_H1))
    story.append(_p(t("pdf.rec.note", lang), _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    if not bundle.interpretation.recommendations:
        story.append(_p(t("pdf.rec.none", lang), _U_BODY))
        return
    header = [t(f"pdf.rec.{k}", lang) for k in ("code", "trigger", "severity", "text")]
    data: list[list] = [header]
    for r in bundle.interpretation.recommendations:
        data.append([
            _p(para_text(r.code, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
            _p(para_text(r.trigger_code, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
            cell_text(_enum_text("severity", r.severity, lang), lang=lang),
            _p(para_text(r.text, CELL_TEXT_LIMIT, lang=lang), _U_CELL),
        ])
    t_ = Table(data, colWidths=[34 * mm, 28 * mm, 16 * mm, 92 * mm], repeatRows=1)
    t_.setStyle(_U_TABLE_STYLE)
    story.append(t_)


#: The works cited in the technical appendix, in their own language (only the
#: lead-in ``pdf.app.references`` is translated).
_REFERENCES = (
    "Montgomery, <i>Introduction to Statistical Quality "
    "Control</i>, 7th ed. (Wiley, 2013); AIAG <i>SPC Reference Manual</i>, "
    "2nd ed. (2005); NIST/SEMATECH <i>e-Handbook of Statistical Methods</i> "
    "§6; David &amp; Nagaraja, <i>Order Statistics</i>, 3rd ed. (Wiley, "
    "2003); Bissell, \"How reliable is your capability index?\", "
    "<i>Applied Statistics</i> 39(3), 1990."
)
#: Equation number of the Cpk interval in Montgomery (not a decimal number).
_CI_EQUATION = "8.24"
#: The capability band edges quoted in the appendix (the default thresholds).
_BAND_EDGES = (1.00, 1.33, 1.67)


def _appendix(story: list, bundle: Optional[AnalysisBundle] = None,
              lang: str = DEFAULT_LANG) -> None:
    """Conventions section; the same for every characteristic (``bundle`` is not read)."""
    story.append(_p(t("pdf.app.h", lang), _U_H1))
    story.append(_p(t("pdf.app.intro", lang), _U_BODY))
    story.append(Spacer(1, 2 * mm))
    marginal, capable, excellent = (_num(x, 2, lang) for x in _BAND_EDGES)
    bullets = [
        t("pdf.app.sigmas", lang),
        t("pdf.app.stability_first", lang),
        t("pdf.app.limits", lang),
        t("pdf.app.run_rules", lang),
        t("pdf.app.ci", lang, eq=_CI_EQUATION),
        t("pdf.app.bands", lang, marginal_min=marginal, capable_min=capable,
          excellent_min=excellent),
        t("pdf.app.zero_variation", lang),
    ]
    for b in bullets:
        story.append(_p(f"• {b}", _U_SMALL))
        story.append(Spacer(1, 1 * mm))
    story.append(Spacer(1, 3 * mm))
    story.append(_p(t("pdf.app.references", lang) + _REFERENCES, _U_SMALL))


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
#: Significant digits of the numbers in the calculations table (``ascii_rows``).
_CALC_DIGITS = 6


def _calculations(story: list, derivations: Sequence[Derivation],
                  lang: str = DEFAULT_LANG) -> None:
    """Appendix: every reported index as formula -> numbers -> value.

    The rows (formulas, numbers, sources) are the derivation layer's English
    text in every language; the heading, the introduction and the column
    names are translated, and the Turkish introduction says so.
    """
    story.append(_p(t("pdf.calc.h", lang), _U_H1))
    story.append(_p(t("pdf.calc.intro", lang, digits=_CALC_DIGITS), _U_BODY))
    data: list[list[object]] = [[t(f"pdf.calc.{k}", lang) for k in
                                 ("quantity", "formula", "numbers", "value", "source")]]
    data += [[cell_text(row[0], lang=lang), _p(para_text(row[1], CELL_TEXT_LIMIT, lang=lang), _U_CELL),
              _p(para_text(row[2], CELL_TEXT_LIMIT, lang=lang), _U_CELL), cell_text(row[3], lang=lang),
              _p(para_text(row[4], CELL_TEXT_LIMIT, lang=lang), _U_CELL)]
             for row in ascii_rows(list(derivations))]
    t_ = Table(data, colWidths=[w * mm for w in (27, 45, 55, 19, 28)], repeatRows=1)
    t_.setStyle(_U_TABLE_STYLE)
    story.append(t_)


def characteristic_story(
    bundle: AnalysisBundle,
    chart_models: Optional[ChartPairModel] = None,
    *,
    derivations: Sequence[Derivation] = (),
    include_appendix: bool = True,
    max_exclusion_notes: Optional[int] = None,
    lang: str = DEFAULT_LANG,
) -> list:
    """The flowables of one characteristic's sections, without the cover.

    Sections 1-6 (methodology, descriptive statistics, SPC, capability,
    conclusions, recommendations), then 7 (technical appendix) unless
    ``include_appendix`` is False, then 8 (calculations) when ``derivations``
    are given. :func:`build_pdf_bytes` puts this after its cover; the study
    report uses it once per characteristic and prints the appendix once.
    ``max_exclusion_notes`` (study report) lists at most that many excluded
    observation notes, within :data:`LIST_TEXT_BUDGET` characters; ``None``
    (the single report) lists them all. Matplotlib figures are closed as soon as they are embedded.

    ``lang`` is the language of the report's own texts (headings, labels,
    numbers); the bundle's texts (interpretation, exclusion notes) are in the
    language they were made in. Raises ``ValueError`` for an unknown language.
    """
    check_lang(lang)
    register_fonts()
    story: list = []
    _methodology(story, bundle, max_exclusion_notes, lang)
    story.append(Spacer(1, 4 * mm))
    _descriptive(story, bundle, lang)
    story.append(PageBreak())
    _spc(story, bundle, chart_models, lang)
    story.append(PageBreak())
    _capability(story, bundle, lang)
    story.append(PageBreak())
    _conclusions(story, bundle, lang)
    story.append(Spacer(1, 5 * mm))
    _recommendations(story, bundle, lang)
    if include_appendix:
        story.append(PageBreak())
        _appendix(story, bundle, lang)
    if derivations:
        story.append(PageBreak())
        _calculations(story, derivations, lang)
    return story


def build_pdf_bytes(
    bundle: AnalysisBundle,
    chart_models: Optional[ChartPairModel] = None,
    *,
    title: Optional[str] = None,
    derivations: Sequence[Derivation] = (),
    lang: str = DEFAULT_LANG,
) -> bytes:
    """Build the full PDF report and return it as bytes.

    ``chart_models`` is the M4 :class:`ChartPairModel`; when provided, both
    charts are rendered via the existing M4 renderer and embedded. When absent
    the SPC section still reports limits/violations from the bundle.
    ``title`` (the document title) defaults to the report title in ``lang``.
    ``lang`` is the language of the report's own texts (see
    :func:`characteristic_story`); build the bundle in the same language.
    Raises ``ValueError`` for an unknown language.
    """
    check_lang(lang)
    register_fonts()
    if title is None:
        title = t("pdf.cover.title", lang)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=cell_text(title, HEADING_TEXT_LIMIT, lang=lang),
        author="SPC / Process Capability Analyzer",
        initialFontName=FONT_REGULAR,  # the canvas' start font; otherwise every page lists Helvetica
    )
    story: list = []
    _cover(story, bundle, lang)
    story.append(PageBreak())
    story.extend(characteristic_story(bundle, chart_models, derivations=derivations, lang=lang))

    doc.build(story)
    return buf.getvalue()


def write_pdf(
    bundle: AnalysisBundle,
    path: str,
    chart_models: Optional[ChartPairModel] = None,
) -> str:
    """Build and save the PDF report to ``path``. Returns the path."""
    data = build_pdf_bytes(bundle, chart_models)
    with open(path, "wb") as f:
        f.write(data)
    return path
