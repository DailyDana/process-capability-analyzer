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
from app.charts.model import ChartPairModel
from app.explain.derivations import Derivation, ascii_rows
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


def clip_text(text: str, limit: int) -> str:
    """``text`` cut to ``limit`` characters, with a visible mark when it was cut."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]} … [truncated, {len(text) - limit:,} more characters]"


def para_text(value: object, limit: int = PARAGRAPH_TEXT_LIMIT) -> str:
    """Untrusted text for a Paragraph: cleaned, clipped, then XML-escaped."""
    return _xml_escape(clip_text(clean_text(value), limit))


def cell_text(value: object, limit: int = CELL_TEXT_LIMIT) -> str:
    """Untrusted text for a plain table cell: cleaned and clipped, not escaped."""
    return clip_text(clean_text(value), limit)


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
             per_item: int = PARAGRAPH_TEXT_LIMIT) -> tuple[list[str], int]:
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
        text = cell_text(item, per_item)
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


def _num(x: Optional[float], decimals: int = 4) -> str:
    """Display formatting; sentinels readable; missing -> NA. Display-only."""
    if x is None:
        return NA
    try:
        fx = float(x)
    except (TypeError, ValueError):
        return NA
    if fx != fx:
        return "NaN"
    if fx == float("inf"):
        return "+inf"
    if fx == float("-inf"):
        return "-inf"
    return f"{fx:,.{decimals}f}"


def _p(text: str, style: ParagraphStyle = _U_BODY) -> Paragraph:
    """A Paragraph of trusted markup; untrusted parts must go through :func:`para_text`."""
    return Paragraph(text, style)


def _kv_table(rows: list[tuple[str, object]], col_widths=(55 * mm, 105 * mm)) -> Table:
    """Field/value table. Both columns wrap; labels and values are treated as untrusted
    (a label can carry the measurement unit)."""
    data = [["Field", "Value"]] + [
        [_p(para_text(k, CELL_TEXT_LIMIT), _U_CELL), _p(para_text(v, CELL_TEXT_LIMIT), _U_CELL)]
        for k, v in rows
    ]
    t = Table(data, colWidths=list(col_widths), repeatRows=1)
    t.setStyle(_U_TABLE_STYLE)
    return t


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
def _cover(story: list, bundle: AnalysisBundle) -> None:
    meta = bundle.meta
    cap = bundle.capability
    interp = bundle.interpretation

    story.append(Spacer(1, 8 * mm))
    story.append(_p("SPC / Process Capability Analysis Report", _U_TITLE))
    subtitle_bits = [b for b in (meta.characteristic, meta.part_id) if b]
    if subtitle_bits:
        story.append(_p(" — ".join(para_text(b, HEADING_TEXT_LIMIT) for b in subtitle_bits),
                        _U_SUB))
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", color=_BRAND, thickness=1.2))
    story.append(Spacer(1, 4 * mm))

    stable_txt = (
        "NOT ASSESSED" if cap.stability is None
        else ("STABLE" if cap.stability.is_stable else "UNSTABLE")
    )
    cpk = cap.capability.cpk if cap.capability else None
    rows: list[tuple[str, object]] = [
        ("Report generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Sample size (N)", cap.n_observations),
        ("Process stability", stable_txt),
        ("Cpk (within)", _num(cpk, 3)),
        ("Ppk (overall)", _num(cap.performance.cpk, 3)),
    ]
    rows = meta.as_rows() + rows
    story.append(_kv_table(rows))
    story.append(Spacer(1, 5 * mm))

    story.append(_p("<b>Executive summary</b>", _U_H2))
    # Headline comes verbatim from the deterministic M5 engine.
    story.append(_p(para_text(interp.headline), _U_BODY))
    if cap.stability is not None and not cap.stability.is_stable:
        story.append(Spacer(1, 2 * mm))
        story.append(_p(
            f"<font color='{LIMIT_RED_HEX}'><b>Stability caution:</b> the process is out "
            "of statistical control. Capability and performance indices in this "
            "report are reported unchanged but must not be interpreted as "
            "reliable evidence of future process performance until the special "
            "causes are removed.</font>", _U_BODY))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(
        f"Overall interpretation severity: "
        f"<b>{para_text(interp.max_severity.value.upper())}</b>. Full statistical "
        "conclusions and engineering recommendations appear in sections 5-6.",
        _U_SMALL))


def _methodology(story: list, bundle: AnalysisBundle, max_notes: Optional[int] = None) -> None:
    story.append(_p("1. Data &amp; Methodology", _U_H1))
    cap = bundle.capability
    spec = cap.spec

    rows: list[tuple[str, object]] = []
    if bundle.methodology is not None:
        rows.extend(bundle.methodology.as_rows())
    else:
        rows.append(("Observations analysed", cap.n_observations))
        if cap.n_subgroups is not None:
            rows.append(("Number of subgroups", cap.n_subgroups))

    rows.extend([
        ("USL", _num(spec.usl)),
        ("LSL", _num(spec.lsl)),
        ("Nominal / target", _num(spec.nominal)),
        ("Measurement unit", spec.unit or NA),
        ("Specification type", "two-sided" if spec.is_two_sided else "one-sided"),
    ])
    story.append(_kv_table(rows))

    if bundle.methodology is not None and bundle.methodology.exclusion_notes:
        story.append(Spacer(1, 3 * mm))
        story.append(_p("<b>Excluded observations</b>", _U_H2))
        notes = bundle.methodology.exclusion_notes
        if max_notes is None:
            for note in notes:
                story.append(_p(f"• {para_text(note)}", _U_SMALL))
        else:
            shown, hidden = budgeted(notes, max_notes)
            for note in shown:
                story.append(_p(f"• {_xml_escape(note)}", _U_SMALL))
            if hidden:
                story.append(_p(
                    f"… and {hidden:,} more excluded observation notes not listed "
                    "(all are counted in the table above).", _U_SMALL))


def _descriptive(story: list, bundle: AnalysisBundle) -> None:
    story.append(_p("2. Descriptive Statistics", _U_H1))
    d = bundle.descriptive
    if d is None:
        story.append(_p("Descriptive statistics were not provided.", _U_BODY))
        return
    unit = bundle.meta.unit or ""
    u = f" {unit}" if unit else ""
    rows = [
        ("N", d.n),
        (f"Mean{u}", _num(d.mean)),
        (f"Median{u}", _num(d.median)),
        (f"Standard deviation (s){u}", _num(d.std_dev)),
        ("Variance", _num(d.variance)),
        (f"Minimum{u}", _num(d.minimum)),
        (f"Maximum{u}", _num(d.maximum)),
        (f"Range{u}", _num(d.value_range)),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(
        "Sample statistics with Bessel's correction (ddof = 1). Values are "
        "rounded for display; all calculations retain full precision.", _U_SMALL))


#: Width of the violations table's "Affected obs." column, and the table's cell padding.
_INDEX_COLUMN_WIDTH = 38 * mm
#: Width of the text frame (A4 with 18 mm side margins).
_FRAME_WIDTH = A4[0] - 36 * mm
_CELL_PADDING = 10.0


def _index_cell(indices: Sequence[int], width: float) -> Paragraph:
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
        return ", ".join(str(i) for i in indices[:k]) + f" … (+{n - k:,} more)"

    lo, hi = 1, bound
    while lo < hi:  # most leading indices that still fit with the mark
        mid = (lo + hi + 1) // 2
        if fits(cut(mid)):
            lo = mid
        else:
            hi = mid - 1
    return Paragraph(cut(lo), style)


def _spc(story: list, bundle: AnalysisBundle,
         chart_models: Optional[ChartPairModel]) -> None:
    story.append(_p("3. SPC Analysis", _U_H1))
    cap = bundle.capability

    if cap.stability is None:
        story.append(_p(
            "Process stability was not assessed for this analysis.", _U_BODY))
    elif cap.stability.is_stable:
        story.append(_p(
            f"<font color='{OK_GREEN_HEX}'><b>Process is statistically STABLE</b> — no "
            "control-rule violations detected.</font>", _U_BODY))
    else:
        story.append(_p(
            f"<font color='{LIMIT_RED_HEX}'><b>Process is statistically UNSTABLE</b> — "
            f"{cap.stability.n_violations} violation(s); rules triggered: "
            f"{para_text(', '.join(cap.stability.triggered_rule_ids))}.</font>", _U_BODY))

    if chart_models is not None:
        for model in (chart_models.location, chart_models.dispersion):
            story.append(Spacer(1, 3 * mm))
            story.append(_p(f"<b>{para_text(model.title, HEADING_TEXT_LIMIT)}</b>", _U_H2))
            rows = [
                ("Center line (CL)", _num(model.center_line)),
                ("Upper control limit (UCL)", _num(model.ucl)),
                ("Lower control limit (LCL)", _num(model.lcl)),
                ("Points plotted", len(model.points)),
                ("Points beyond limits",
                 sum(1 for pt in model.points if pt.beyond_limits)),
            ]
            story.append(_kv_table(rows))
            story.append(Spacer(1, 2 * mm))
            # The axis label carries the unit: give matplotlib a safe copy.
            fig = chart_render.render_chart(dataclasses.replace(
                model, title=_chart_label(model.title), x_label=_chart_label(model.x_label),
                y_label=_chart_label(model.y_label)))
            try:
                story.append(_chart_image(fig))
            finally:
                import matplotlib.pyplot as plt
                plt.close(fig)

    story.append(Spacer(1, 3 * mm))
    story.append(_p("<b>Rule violations</b>", _U_H2))
    if not bundle.violations:
        story.append(_p("No SPC rule violations detected.", _U_BODY))
    else:
        header = ["Rule ID", "Rule name", "Rule set", "Direction",
                  "Affected obs.", "Explanation"]
        data: list[list] = [header]
        for v in bundle.violations:
            data.append([
                cell_text(v.rule_id),
                _p(para_text(v.rule_name, CELL_TEXT_LIMIT), _U_CELL),
                cell_text(v.rule_set.value),
                cell_text(v.direction.value),
                _index_cell(v.indices, _INDEX_COLUMN_WIDTH - _CELL_PADDING),
                _p(para_text(v.explanation, CELL_TEXT_LIMIT), _U_CELL),
            ])
        t = Table(data,
                  colWidths=[15 * mm, 26 * mm, 27 * mm, 19 * mm, _INDEX_COLUMN_WIDTH, 45 * mm],
                  repeatRows=1)
        t.setStyle(_U_TABLE_STYLE)
        story.append(t)


def _capability(story: list, bundle: AnalysisBundle) -> None:
    story.append(_p("4. Capability &amp; Performance", _U_H1))
    cap = bundle.capability

    if cap.stability is not None and not cap.stability.is_stable:
        story.append(_p(
            f"<font color='{LIMIT_RED_HEX}'><b>Important:</b> the process is unstable; "
            "the indices below do not constitute trustworthy evidence of future "
            "performance (see section 3).</font>", _U_BODY))
        story.append(Spacer(1, 2 * mm))

    story.append(_p("<b>Within-subgroup capability (short-term)</b>", _U_H2))
    story.append(_p(
        "Estimated from within-subgroup variation only — the process's inherent "
        "capability if it held still. Question answered: <i>can the stable "
        "process meet the specification?</i>", _U_SMALL))
    if cap.capability is None:
        story.append(_p(
            "No within-subgroup sigma was available for this data regime; "
            "Cp/Cpk are not reported.", _U_BODY))
    else:
        c = cap.capability
        rows = [
            ("sigma (within)", _num(cap.sigma_within, 6)),
            ("Cp", _num(c.cp, 3)),
            ("Cpk", _num(c.cpk, 3)),
            ("Cpu", _num(c.cpu, 3)),
            ("Cpl", _num(c.cpl, 3)),
        ]
        if cap.sigma_level_within is not None:
            rows += [
                ("Sigma level / Z-bench (within)", _num(cap.sigma_level_within.z_bench, 3)),
                ("DPMO (within)", _num(cap.sigma_level_within.dpmo, 1)),
            ]
        story.append(_kv_table(rows))

    story.append(Spacer(1, 3 * mm))
    story.append(_p("<b>Overall process performance (long-term)</b>", _U_H2))
    story.append(_p(
        "Estimated from the total variation of all observations, including "
        "drift and shifts between subgroups. Question answered: <i>how did the "
        "process actually perform over the whole study?</i>", _U_SMALL))
    p = cap.performance
    rows = [
        ("sigma (overall)", _num(cap.sigma_overall, 6)),
        ("Pp", _num(p.cp, 3)),
        ("Ppk", _num(p.cpk, 3)),
        ("Ppu", _num(p.cpu, 3)),
        ("Ppl", _num(p.cpl, 3)),
        ("Sigma level / Z-bench (overall)", _num(cap.sigma_level_overall.z_bench, 3)),
        ("DPMO (overall)", _num(cap.sigma_level_overall.dpmo, 1)),
    ]
    story.append(_kv_table(rows))

    if cap.cpk_ci is not None:
        ci = cap.cpk_ci
        story.append(Spacer(1, 3 * mm))
        story.append(_p("<b>Cpk confidence interval</b>", _U_H2))
        story.append(_p(
            f"Approximate {ci.confidence * 100:.0f}% interval: "
            f"[{_num(ci.lower, 3)}, {_num(ci.upper, 3)}] "
            "(Bissell 1990 / Montgomery large-sample normal approximation — "
            "<b>not an exact interval</b>).", _U_BODY))
        for cav in ci.caveats:
            story.append(_p(f"• {para_text(cav)}", _U_SMALL))

    if cap.warnings:
        story.append(Spacer(1, 3 * mm))
        story.append(_p("<b>Reliability warnings</b>", _U_H2))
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
                f"[{para_text(w.severity.value.upper())}] <b>{para_text(w.code)}</b></font>"
                f" — {para_text(w.message)}",
                _U_SMALL))

    if cap.normality is not None:
        story.append(Spacer(1, 2 * mm))
        verdict = {True: "not rejected", False: "REJECTED",
                   None: "not testable"}[cap.normality.normal]
        story.append(_p(
            f"<b>Normality:</b> {verdict}"
            + (f" (Shapiro-Wilk p = {_num(cap.normality.shapiro_p, 4)})"
               if cap.normality.shapiro_p is not None else "")
            + (f". {para_text(cap.normality.note)}" if cap.normality.note else ""),
            _U_SMALL))


def _conclusions(story: list, bundle: AnalysisBundle) -> None:
    story.append(_p("5. Statistical Conclusions", _U_H1))
    story.append(_p(
        "Factual statements produced by the deterministic rule-based "
        "interpretation engine. These describe what the numbers say; they "
        "contain no advice.", _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    header = ["Code", "Topic", "Severity", "Conclusion"]
    data: list[list] = [header]
    for c in bundle.interpretation.conclusions:
        data.append([
            _p(para_text(c.code, CELL_TEXT_LIMIT), _U_CELL),
            cell_text(c.topic.value),
            cell_text(c.severity.value),
            _p(para_text(c.text, CELL_TEXT_LIMIT), _U_CELL),
        ])
    t = Table(data, colWidths=[30 * mm, 26 * mm, 16 * mm, 98 * mm], repeatRows=1)
    t.setStyle(_U_TABLE_STYLE)
    story.append(t)


def _recommendations(story: list, bundle: AnalysisBundle) -> None:
    story.append(_p("6. Engineering Recommendations", _U_H1))
    story.append(_p(
        "Suggested actions tied to the identified conditions. These are "
        "engineering judgments, <b>not statistical facts</b>; each cites the "
        "conclusion that triggered it.", _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    if not bundle.interpretation.recommendations:
        story.append(_p("No specific actions are indicated.", _U_BODY))
        return
    header = ["Code", "Trigger", "Severity", "Recommended action"]
    data: list[list] = [header]
    for r in bundle.interpretation.recommendations:
        data.append([
            _p(para_text(r.code, CELL_TEXT_LIMIT), _U_CELL),
            _p(para_text(r.trigger_code, CELL_TEXT_LIMIT), _U_CELL),
            cell_text(r.severity.value),
            _p(para_text(r.text, CELL_TEXT_LIMIT), _U_CELL),
        ])
    t = Table(data, colWidths=[34 * mm, 28 * mm, 16 * mm, 92 * mm], repeatRows=1)
    t.setStyle(_U_TABLE_STYLE)
    story.append(t)


def _appendix(story: list, bundle: Optional[AnalysisBundle] = None) -> None:
    """Conventions section; the same for every characteristic (``bundle`` is not read)."""
    story.append(_p("7. Technical Appendix", _U_H1))
    story.append(_p(
        "The complete controlled methodology — every formula, constant, "
        "assumption, convention flag, and literature reference used by this "
        "analysis — is maintained in the project document "
        "<b>docs/FORMULAS.md</b>. That document is the single authoritative "
        "source; this appendix summarizes the conventions relevant to reading "
        "this report and deliberately does not duplicate the formula "
        "derivations.", _U_BODY))
    story.append(Spacer(1, 2 * mm))
    bullets = [
        "<b>Cp/Cpk vs Pp/Ppk:</b> Cp/Cpk use within-subgroup (short-term) sigma "
        "(R-bar/d2, S-bar/c4, pooled, or MR-bar/d2 depending on regime); Pp/Ppk "
        "use the overall (long-term) sample standard deviation of all pooled "
        "observations. They are never interchanged.",
        "<b>Stability before capability:</b> SPC control rules are evaluated "
        "before capability. Capability indices computed on an unstable process "
        "are reported but explicitly caveated.",
        "<b>Control limits:</b> Shewhart 3-sigma limits from the published "
        "control-chart constants (Montgomery Appendix VI / ASTM STP-15D), "
        "computed by the validated limit calculators.",
        "<b>Run rules:</b> Western Electric (4 rules) and Nelson (8 rules) are "
        "implemented as distinct sets with their canonical run lengths "
        "(e.g. WE4 = 8 points on one side; Nelson N2 = 9).",
        "<b>Cpk confidence interval:</b> Bissell (1990) / Montgomery eq. 8.24 "
        "large-sample normal approximation; approximate by construction and "
        "invalid under non-normality or instability (caveats attached).",
        "<b>Capability bands</b> (inadequate &lt; 1.00 ≤ marginal &lt; 1.33 ≤ "
        "capable &lt; 1.67 ≤ excellent) are configurable engineering "
        "interpretation conventions, not universal statistical laws.",
        "<b>Zero variation:</b> indices are reported as +inf sentinels with a "
        "gauge-resolution warning; they are never silently dropped.",
    ]
    for b in bullets:
        story.append(_p(f"• {b}", _U_SMALL))
        story.append(Spacer(1, 1 * mm))
    story.append(Spacer(1, 3 * mm))
    story.append(_p(
        "Primary references: Montgomery, <i>Introduction to Statistical Quality "
        "Control</i>, 7th ed. (Wiley, 2013); AIAG <i>SPC Reference Manual</i>, "
        "2nd ed. (2005); NIST/SEMATECH <i>e-Handbook of Statistical Methods</i> "
        "§6; David &amp; Nagaraja, <i>Order Statistics</i>, 3rd ed. (Wiley, "
        "2003); Bissell, \"How reliable is your capability index?\", "
        "<i>Applied Statistics</i> 39(3), 1990.", _U_SMALL))


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def _calculations(story: list, derivations: Sequence[Derivation]) -> None:
    """Appendix: every reported index as formula -> numbers -> value."""
    story.append(_p("8. Calculations", _U_H1))
    story.append(_p(
        "Each reported index, with its formula, the inputs filled in and the source. "
        "Numbers are shown to 6 significant digits; the results are computed at full precision.", _U_BODY))
    data: list[list[object]] = [["Quantity", "Formula", "With the numbers", "Value", "Source"]]
    data += [[cell_text(row[0]), _p(para_text(row[1], CELL_TEXT_LIMIT), _U_CELL),
              _p(para_text(row[2], CELL_TEXT_LIMIT), _U_CELL), cell_text(row[3]),
              _p(para_text(row[4], CELL_TEXT_LIMIT), _U_CELL)]
             for row in ascii_rows(list(derivations))]
    t = Table(data, colWidths=[w * mm for w in (27, 45, 55, 19, 28)], repeatRows=1)
    t.setStyle(_U_TABLE_STYLE)
    story.append(t)


def characteristic_story(
    bundle: AnalysisBundle,
    chart_models: Optional[ChartPairModel] = None,
    *,
    derivations: Sequence[Derivation] = (),
    include_appendix: bool = True,
    max_exclusion_notes: Optional[int] = None,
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
    """
    register_fonts()
    story: list = []
    _methodology(story, bundle, max_exclusion_notes)
    story.append(Spacer(1, 4 * mm))
    _descriptive(story, bundle)
    story.append(PageBreak())
    _spc(story, bundle, chart_models)
    story.append(PageBreak())
    _capability(story, bundle)
    story.append(PageBreak())
    _conclusions(story, bundle)
    story.append(Spacer(1, 5 * mm))
    _recommendations(story, bundle)
    if include_appendix:
        story.append(PageBreak())
        _appendix(story, bundle)
    if derivations:
        story.append(PageBreak())
        _calculations(story, derivations)
    return story


def build_pdf_bytes(
    bundle: AnalysisBundle,
    chart_models: Optional[ChartPairModel] = None,
    *,
    title: str = "SPC / Process Capability Analysis Report",
    derivations: Sequence[Derivation] = (),
) -> bytes:
    """Build the full PDF report and return it as bytes.

    ``chart_models`` is the M4 :class:`ChartPairModel`; when provided, both
    charts are rendered via the existing M4 renderer and embedded. When absent
    the SPC section still reports limits/violations from the bundle.
    """
    register_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=cell_text(title, HEADING_TEXT_LIMIT),
        author="SPC / Process Capability Analyzer",
        initialFontName=FONT_REGULAR,  # the canvas' start font; otherwise every page lists Helvetica
    )
    story: list = []
    _cover(story, bundle)
    story.append(PageBreak())
    story.extend(characteristic_story(bundle, chart_models, derivations=derivations))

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
