"""One PDF for a capability study: every characteristic of a study in a single report.

Order: a cover (title, :class:`StudyMeta` fields, source file, number of
characteristics and how many fall in each status), the summary table (worst
first, the study's ``ranked`` order), the characteristics that could not be
analysed with their reasons and the data columns that had no specification,
the notes the file loader wrote, then one section per analysed characteristic
on a new page (the single-characteristic report's sections without its cover
and technical appendix) and, at the end, the technical appendix once. Every
page carries ``Page <n>`` and the study title in its footer.

Nothing is computed here: every number comes from the study's results.

Text from the customer's file (names, units, file names, error texts, loader
warnings) is cleaned, clipped and escaped with the helpers of
:mod:`app.reporting.pdf_report` before it reaches the PDF.

Layering: the study types are imported for type checking only; at run time
this module does not import :mod:`app.services`, and statuses are compared
as their ``.value`` strings.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional, Sequence
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer, Table

from app.explain.derivations import capability_derivations
from app.reporting.fonts import FONT_BOLD, FONT_REGULAR, register_fonts
from app.reporting.pdf_report import (
    HEADING_TEXT_LIMIT,
    NA,
    LIMIT_RED_HEX,
    OK_GREEN_HEX,
    _U_BODY,
    _U_H1,
    _U_H2,
    _U_SMALL,
    _U_TABLE_STYLE,
    _U_TITLE,
    _appendix,
    _kv_table,
    _num,
    _p,
    budgeted,
    cell_text,
    characteristic_story,
    clip_text,
    clean_text,
    fit_width,
    para_text,
)

if TYPE_CHECKING:  # pragma: no cover - types only (no services import at run time)
    from app.services.study import CharacteristicResult, StudyOutcome

__all__ = [
    "DEFAULT_TITLE",
    "STATUS_LABELS",
    "SUMMARY_KEYS",
    "SUMMARY_NOTE_LIMIT",
    "WARNING_TEXT_LIMIT",
    "MAX_LISTED_ITEMS",
    "STUDY_MAX_EXCLUSION_NOTES",
    "UNNAMED",
    "ROUNDING_NOTE",
    "StudyMeta",
    "summary_rows",
    "summary_table",
    "listed_warnings",
    "build_study_pdf_bytes",
]

#: Title used when :attr:`StudyMeta.title` is None.
DEFAULT_TITLE = "Process Capability Study"

#: ``StudyStatus.value`` -> label, worst first.
STATUS_LABELS = {
    "failed": "Not analysed",
    "indeterminate": "Not assessable",
    "unstable": "Unstable",
    "not_capable": "Not capable",
    "marginal": "Marginal",
    "capable": "Capable",
}

#: Keys of every :func:`summary_rows` dict, in column order.
SUMMARY_KEYS = ("rank", "name", "unit", "n", "chart", "stable", "cp", "cpk", "pp", "ppk", "status", "note")
_SUMMARY_HEADER = ["#", "Characteristic", "Unit", "n", "Chart", "Stable", "Cp", "Cpk", "Pp", "Ppk",
                   "Status", "Note"]

#: One line under the summary table (decision 6).
ROUNDING_NOTE = (
    "Indices are rounded for display. Status uses the unrounded indices: "
    "1.3296 shows as 1.330 but is below the 1.33 limit."
)
#: Shown for a characteristic whose name is empty or only blanks.
UNNAMED = "(unnamed)"
#: Longest note in the summary table (the full reason is in "Not analysed").
SUMMARY_NOTE_LIMIT = 80
#: Longest single loader warning printed.
WARNING_TEXT_LIMIT = 1000
#: Most failed characteristics, unspecified columns or warnings listed one by one.
MAX_LISTED_ITEMS = 200
#: Most excluded-observation notes listed per characteristic in the study report.
STUDY_MAX_EXCLUSION_NOTES = 50

#: Status colour (hex, from the report's one colour source) in the summary table and
#: the section headings; other statuses are plain.
_STATUS_COLOURS = {
    "failed": LIMIT_RED_HEX,
    "unstable": LIMIT_RED_HEX,
    "not_capable": LIMIT_RED_HEX,
    "capable": OK_GREEN_HEX,
}

_PAGE_WIDTH, _PAGE_HEIGHT = A4
_MARGIN_X = 18 * mm
_FRAME_WIDTH = _PAGE_WIDTH - 2 * _MARGIN_X
#: Summary table in the PDF: every column but "Note" (the notes are listed under
#: the table, so long words are never broken in a narrow column). Widths in mm
#: add up to the frame width (174 mm); every cell is one plain line. Rank and n are
#: always digits: up to 9 999 and 9 999 999 at full size, larger ones in a smaller
#: font (decision 5). Indices take their shortest form (decision 2). Only the name
#: and unit are cut with "…".
_SUMMARY_PDF_COLUMNS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
_SUMMARY_WIDTHS_MM = (10, 30, 14, 14, 11, 12, 15, 15, 15, 15, 23)
_SUMMARY_FONT_SIZE = 7.5
_SUMMARY_PADDING = 3  # points, left and right
_INDEX_COLUMNS = (6, 7, 8, 9)


@dataclass(frozen=True, slots=True)
class StudyMeta:
    """What the cover says about the study (all optional)."""

    title: Optional[str] = None             # None -> DEFAULT_TITLE
    part_id: Optional[str] = None
    customer: Optional[str] = None
    prepared_by: Optional[str] = None
    timestamp: Optional[str] = None         # shown as given; None -> generated at build time
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def _status(result: "CharacteristicResult") -> str:
    return getattr(result.status, "value", result.status)


def _name(result: "CharacteristicResult") -> str:
    name = result.spec.name
    return "" if name is None else str(name).strip()


def _shown_name(name: str) -> str:
    """A name for display: :data:`UNNAMED` when it is empty, only blanks, or nothing
    is left of it once cleaned (e.g. only soft hyphens)."""
    return name if clean_text(name).strip() else UNNAMED


def _note(result: "CharacteristicResult") -> str:
    """The failure reason; else left-out subgroups and a small sample (decision F5), joined."""
    if _status(result) == "failed":
        return result.outcome.error or ""
    parts = []
    if result.dropped_subgroups:
        k = len(result.dropped_subgroups)
        parts.append(f"{k} incomplete subgroup{'s' if k != 1 else ''} left out")
    capability = result.outcome.capability
    if capability is not None and any(
        getattr(w, "code", None) == "small_sample" for w in capability.warnings
    ):
        parts.append(f"small sample (n = {result.outcome.n_used})")
    return "; ".join(parts)


def summary_rows(study: "StudyOutcome") -> list[dict[str, object]]:
    """One dict per characteristic in the study's ranked order (worst first).

    Raw, language-independent values: ``rank`` (1-based position), ``name``,
    ``unit`` (``""`` if none), ``n`` (observations analysed), ``chart`` (the
    report's chart label, ``""`` when not analysed), ``stable`` (None when not
    assessed), ``cp``/``cpk``/``pp``/``ppk`` (unformatted floats or None),
    ``status`` (``StudyStatus.value``) and ``note`` (the failure reason, or
    remarks about left-out subgroups and a small sample, or ``""``). Texts are as given, not
    cleaned for display.
    """
    rows: list[dict[str, object]] = []
    for rank, index in enumerate(study.ranked, start=1):
        r = study.results[index]
        analysed = r.bundle is not None
        cap = r.outcome.capability if analysed else None
        within = cap.capability if cap is not None else None
        overall = cap.performance if cap is not None else None
        stability = r.outcome.stability if analysed else None
        methodology = r.bundle.methodology if analysed else None
        rows.append({
            "rank": rank,
            "name": _name(r),
            "unit": "" if r.spec.unit is None else str(r.spec.unit),
            "n": int(r.outcome.n_used) if analysed else None,
            "chart": (methodology.chart_type or "") if methodology is not None else "",
            "stable": bool(stability.is_stable) if stability is not None else None,
            "cp": within.cp if within is not None else None,
            "cpk": within.cpk if within is not None else None,
            "pp": overall.cp if overall is not None else None,
            "ppk": overall.cpk if overall is not None else None,
            "status": _status(r),
            "note": _note(r),
        })
    return rows


def _index_text(value: object) -> str:
    """An index with 3 decimals and no thousands separator, as the PDF prints it (F6)."""
    text = _num(value, 3)
    if value is None or isinstance(value, bool) or text in (NA, "NaN", "+inf", "-inf"):
        return text
    return format(float(value), ".3f")


def _yes_no(value: Optional[bool]) -> str:
    return NA if value is None else ("yes" if value else "no")


def _status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def summary_table(study: "StudyOutcome") -> tuple[list[str], list[list[str]]]:
    """The summary as display text: header and one row of strings per characteristic.

    Indices with 3 decimals and no thousands separator, missing values ``n/a``, non-finite ones ``+inf``,
    ``-inf`` or ``NaN``; texts cleaned (line breaks and control characters
    visible) and clipped; an empty name shows as :data:`UNNAMED`. The PDF and
    the console print this same table (the PDF lists the notes under it).
    """
    rows = []
    for row in summary_rows(study):
        rows.append([
            str(row["rank"]),
            cell_text(_shown_name(str(row["name"]))),
            cell_text(row["unit"]),
            NA if row["n"] is None else str(row["n"]),
            cell_text(row["chart"]),
            _yes_no(row["stable"]),
            _index_text(row["cp"]),
            _index_text(row["cpk"]),
            _index_text(row["pp"]),
            _index_text(row["ppk"]),
            cell_text(_status_label(str(row["status"]))),
            cell_text(row["note"], SUMMARY_NOTE_LIMIT),
        ])
    return list(_SUMMARY_HEADER), rows


def _fits(text: str, width: float, font: str, size: float) -> bool:
    return stringWidth(text, font, size) <= width


def _fit_number(value: object, width: float, font: str, size: float) -> str:
    """An index cell that fits its column without cutting a digit (decision 2).

    3 decimals, then fewer decimals (``-2949.123`` -> ``-2949.1`` -> ``-2949``),
    then the exponent form (``3.3e+08``, ``-1e+300``); no thousands separator.
    Missing and non-finite values as in the table (``n/a``, ``+inf``, ``-inf``,
    ``NaN``). When nothing fits, the shortest exponent form (never ``…``).
    """
    if value is None or isinstance(value, bool):
        return _num(value, 3)
    x = float(value)
    if not math.isfinite(x):
        return _num(x, 3)
    candidates = [format(x, f".{d}f") for d in (3, 1, 0)]   # decision 2: 3, then 1, then 0
    candidates += [format(x, spec) for spec in (".3g", ".2g", ".1g", ".0e")]
    for text in candidates:
        if _fits(text, width, font, size):
            return text
    return candidates[-1]


def _whole_number(value: int, width: float, font: str, size: float) -> tuple[str, float]:
    """A rank or count in digits (decision 5), and the font size that fits it in ``width``."""
    text = str(int(value))
    full = stringWidth(text, font, size)
    if full <= width:
        return text, size
    return text, size * width / full * 0.999   # smaller font, never an exponent or a cut


class _SummaryTable(Table):
    """The summary table with a note drawn under its last row, on the same page.

    The note is part of the piece of the table that holds the last row: when
    the table is split, the room for the note is kept on the last page, so the
    note never moves alone onto the next page. Pieces made by a split are
    plain tables (``_note`` None) unless they hold the last row.
    """

    _note = None
    _gap = 0.0

    def with_note(self, note, gap: float) -> "_SummaryTable":
        self._note, self._gap = note, gap
        return self

    def _note_height(self, width: float) -> float:
        """Gap, the note's own space before (as between two flowables) and its height.

        ``width`` is the frame's available width: the note is laid out as a
        paragraph of the frame, not of the table (which may be a little wider).
        """
        return self._gap + self._note.getSpaceBefore() + self._note.wrap(width, 10_000)[1]

    def getSpaceAfter(self):
        return super().getSpaceAfter() if self._note is None else self._note.getSpaceAfter()

    def wrap(self, availWidth, availHeight):
        width, height = super().wrap(availWidth, availHeight)
        if self._note is None:
            return width, height
        self._avail_width = availWidth
        return width, height + self._note_height(availWidth)

    def split(self, availWidth, availHeight):
        if self._note is None:
            return super().split(availWidth, availHeight)
        _, table_height = super().wrap(availWidth, availHeight)
        if table_height > availHeight:   # breaks anyway: where it would without the note
            parts = super().split(availWidth, availHeight)
        else:                            # fits alone, not with the note: keep room for it
            parts = super().split(availWidth, availHeight - self._note_height(availWidth))
        if len(parts) != 2:
            return []
        parts[-1].with_note(self._note, self._gap)
        return parts

    def draw(self):
        if self._note is None:
            return super().draw()
        self.canv.saveState()
        self.canv.translate(0, self._note_height(self._avail_width))
        super().draw()
        self.canv.restoreState()
        # Where the frame would put the note: the table was shifted by its
        # alignment when it is wider or narrower than the frame.
        spare = self._avail_width - self._width
        shift = {"CENTER": 0.5 * spare, "CENTRE": 0.5 * spare, "RIGHT": spare}.get(
            str(self.hAlign).upper(), 0.0)
        self._note.drawOn(self.canv, -shift, 0)


def _summary_flowable(study: "StudyOutcome") -> list:
    """The summary table (one plain line per cell, fitted to its column) and the notes under it."""
    header, rows = summary_table(study)
    raw = summary_rows(study)
    widths = [w * mm for w in _SUMMARY_WIDTHS_MM]
    size = _SUMMARY_FONT_SIZE
    keys = ("cp", "cpk", "pp", "ppk")
    data: list[list[object]] = [
        [fit_width(header[c], widths[k] - 2 * _SUMMARY_PADDING, FONT_BOLD, size)
         for k, c in enumerate(_SUMMARY_PDF_COLUMNS)]
    ]
    shrink: list[tuple[int, int, float]] = []   # (column, row, font size) of shrunk cells
    for r, (row, raw_row) in enumerate(zip(rows, raw), start=1):
        cells: list[object] = []
        for k, c in enumerate(_SUMMARY_PDF_COLUMNS):
            room = widths[k] - 2 * _SUMMARY_PADDING
            font = FONT_BOLD if (c == 10 and raw_row["status"] in _STATUS_COLOURS) else FONT_REGULAR
            if c in _INDEX_COLUMNS:
                cells.append(_fit_number(raw_row[keys[c - 6]], room, font, size))
            elif c in (0, 3) and raw_row["rank" if c == 0 else "n"] is not None:
                text, cell_size = _whole_number(raw_row["rank" if c == 0 else "n"], room, font, size)
                cells.append(text)
                if cell_size != size:
                    shrink.append((k, r, cell_size))
            elif c == 3:
                cells.append(NA)
            else:
                cells.append(fit_width(row[c], room, font, size))
        data.append(cells)
    table = _SummaryTable(data, colWidths=widths, repeatRows=1)
    table.setStyle(_U_TABLE_STYLE)
    table.setStyle([
        ("FONTSIZE", (0, 0), (-1, -1), size),
        ("LEFTPADDING", (0, 0), (-1, -1), _SUMMARY_PADDING),
        ("RIGHTPADDING", (0, 0), (-1, -1), _SUMMARY_PADDING),
    ])
    for k, r, cell_size in shrink:
        table.setStyle([("FONTSIZE", (k, r), (k, r), cell_size)])
    for i, raw_row in enumerate(raw, start=1):
        colour = _STATUS_COLOURS.get(str(raw_row["status"]))
        if colour is not None:
            table.setStyle([("TEXTCOLOR", (10, i), (10, i), colors.HexColor(colour)),
                            ("FONTNAME", (10, i), (10, i), FONT_BOLD)])
    out: list = [table.with_note(_p(ROUNDING_NOTE, _U_SMALL), 1 * mm)]
    # Notes for analysed characteristics (failure reasons are in "Not analysed").
    noted = [(row, raw_row) for row, raw_row in zip(rows, raw)
             if raw_row["note"] and raw_row["status"] != "failed"]
    if noted:
        out.append(Spacer(1, 2 * mm))
        shown, hidden = budgeted([f"{row[0]}. {row[1]}: {row[11]}" for row, _ in noted],
                                 MAX_LISTED_ITEMS)
        for item in shown:
            out.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
        if hidden:
            out.append(_p(f"… and {hidden:,} more notes not listed.", _U_SMALL))
    return out


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------
def _title(meta: StudyMeta) -> str:
    """The title, or :data:`DEFAULT_TITLE` when it is None or nothing is left of it once cleaned."""
    if meta.title is None or not clean_text(meta.title).strip():
        return DEFAULT_TITLE
    return str(meta.title)


def _given(value: object) -> bool:
    """Whether a cover field has something to show (not None, not blank once cleaned)."""
    return value is not None and bool(clean_text(value).strip())


def _bullets(story: list, items: Sequence[str], limit: int, what: str) -> None:
    """One small paragraph per item (cleaned, clipped, escaped).

    At most :data:`MAX_LISTED_ITEMS` items and ``LIST_TEXT_BUDGET``
    characters; the rest is counted ("… and N more").
    """
    shown, hidden = budgeted(items, MAX_LISTED_ITEMS, per_item=limit)
    for item in shown:
        story.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
    if hidden > 0:
        story.append(_p(f"… and {hidden:,} more {what} not listed.", _U_SMALL))


def _cover(story: list, study: "StudyOutcome", meta: StudyMeta, n_warnings: int) -> None:
    story.append(Spacer(1, 6 * mm))
    story.append(_p(para_text(_title(meta), HEADING_TEXT_LIMIT), _U_TITLE))
    story.append(Spacer(1, 3 * mm))
    timestamp = (
        meta.timestamp if meta.timestamp is not None
        else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )
    rows: list[tuple[str, object]] = [
        (label, value) for label, value in (
            ("Part ID", meta.part_id),
            ("Customer", meta.customer),
            ("Prepared by", meta.prepared_by),
            ("Report generated", timestamp),
            ("Source file", study.source_name or None),
        ) if _given(value)
    ]
    rows.append(("Characteristics", len(study.results)))
    counts = {value: 0 for value in STATUS_LABELS}
    for r in study.results:
        counts[_status(r)] = counts.get(_status(r), 0) + 1
    rows += [(_status_label(value), count) for value, count in counts.items()]
    if study.unspecified_columns:
        rows.append(("Columns without a specification", len(study.unspecified_columns)))
    if n_warnings:
        rows.append(("Notes from reading the files", n_warnings))
    story.append(_kv_table(rows))
    if meta.notes:
        story.append(Spacer(1, 3 * mm))
        story.append(_p("<b>Notes</b>", _U_H2))
        story.append(_p(para_text(meta.notes), _U_BODY))
    if not study.ok and study.error:
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<font color='{LIMIT_RED_HEX}'>{para_text(study.error)}</font>", _U_BODY))


def _not_analysed(story: list, study: "StudyOutcome") -> None:
    failed = [study.results[i] for i in study.ranked if _status(study.results[i]) == "failed"]
    if not failed and not study.unspecified_columns:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Not analysed", _U_H1))
    if failed:
        story.append(_p(
            "These characteristics have a specification but could not be analysed:", _U_BODY))
        reasons, hidden = budgeted([r.outcome.error or "No reason was given." for r in failed],
                                   MAX_LISTED_ITEMS)
        for r, reason in zip(failed, reasons):
            name = cell_text(_shown_name(_name(r)), HEADING_TEXT_LIMIT)
            story.append(_p(f"• <b>{_xml_escape(name)}</b> — {_xml_escape(reason)}", _U_SMALL))
        if hidden > 0:
            story.append(_p(f"… and {hidden:,} more characteristics not listed.", _U_SMALL))
    if study.unspecified_columns:
        story.append(Spacer(1, 2 * mm))
        story.append(_p(
            "These data columns have no row in the specification table and were not analysed:",
            _U_BODY))
        _bullets(story, list(study.unspecified_columns), HEADING_TEXT_LIMIT, "columns")


def listed_warnings(warnings: Sequence[str]) -> tuple[list[str], int]:
    """The loader notes the report lists (cleaned, clipped), and how many it leaves out.

    The one place the cut is made: at most :data:`MAX_LISTED_ITEMS` notes and
    ``LIST_TEXT_BUDGET`` characters, taken from the start of the list (the
    loader puts the most important first). The console uses it to say whether
    the report has the notes it does not print.
    """
    return budgeted([str(w) for w in warnings], MAX_LISTED_ITEMS, per_item=WARNING_TEXT_LIMIT)


def _warnings(story: list, warnings: Sequence[str]) -> None:
    if not warnings:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Notes from reading the files", _U_H1))
    story.append(_p(
        "What the loader noticed in the data and specification files "
        "(values it could not read with certainty, ignored columns, rows with errors).",
        _U_SMALL))
    shown, hidden = listed_warnings(warnings)
    for item in shown:
        story.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
    if hidden > 0:
        story.append(_p(f"… and {hidden:,} more notes not listed.", _U_SMALL))


def _characteristic(
    story: list, rank: int, result: "CharacteristicResult", include_calculations: bool
) -> None:
    unit = clean_text(result.spec.unit).strip() if result.spec.unit is not None else ""
    heading = para_text(_shown_name(_name(result)), HEADING_TEXT_LIMIT)
    if unit:
        heading += f" ({para_text(unit, HEADING_TEXT_LIMIT)})"
    story.append(PageBreak())
    story.append(_p(f"{rank}. {heading}", _U_H1))
    status = _status(result)
    label = para_text(_status_label(status), HEADING_TEXT_LIMIT)
    colour = _STATUS_COLOURS.get(status)
    shown = f"<font color='{colour}'>{label}</font>" if colour else label
    story.append(_p(f"<b>Status:</b> {shown}", _U_BODY))
    outcome = result.outcome
    if outcome.interpretation is not None:
        story.append(_p(para_text(outcome.interpretation.headline), _U_BODY))
    story.append(Spacer(1, 3 * mm))
    derivations = ()
    if include_calculations and outcome.capability is not None:
        derivations = capability_derivations(
            outcome.capability, outcome.within_estimator_used, outcome.within_detail
        )
    story.extend(characteristic_story(
        result.bundle, outcome.chart_models, derivations=derivations, include_appendix=False,
        max_exclusion_notes=STUDY_MAX_EXCLUSION_NOTES,
    ))


def _footer_painter(title: str):
    text_width = _FRAME_WIDTH - 25 * mm

    def paint(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.drawString(_MARGIN_X, 9 * mm, fit_width(title, text_width))
        canvas.drawRightString(_PAGE_WIDTH - _MARGIN_X, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    return paint


def build_study_pdf_bytes(
    study: "StudyOutcome",
    meta: StudyMeta = StudyMeta(),
    *,
    include_calculations: bool = False,
    warnings: Sequence[str] = (),
) -> bytes:
    """The study report as PDF bytes.

    ``warnings`` are the file loader's notes (``StudyInput.warnings``); the
    study outcome does not carry them, so the caller passes them here. They are
    listed after the "Not analysed" section, each cleaned and clipped to
    :data:`WARNING_TEXT_LIMIT` characters, at most :data:`MAX_LISTED_ITEMS`.
    ``include_calculations`` adds each characteristic's calculations table.
    Works for any study, including one where nothing could be analysed.
    """
    register_fonts()
    title = _title(meta)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=_MARGIN_X,
        rightMargin=_MARGIN_X,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=cell_text(title, HEADING_TEXT_LIMIT),
        author="SPC / Process Capability Analyzer",
        initialFontName=FONT_REGULAR,
    )
    warnings = [str(w) for w in warnings]
    story: list = []
    _cover(story, study, meta, len(warnings))
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Summary", _U_H1))
    story.append(_p(
        "Worst first: by status, then by the smaller of Cpk and Ppk. "
        "Cp/Cpk use the within-subgroup sigma, Pp/Ppk the overall sigma.", _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    story.extend(_summary_flowable(study))
    _not_analysed(story, study)
    _warnings(story, warnings)

    analysed = [(rank, study.results[i]) for rank, i in enumerate(study.ranked, start=1)
                if study.results[i].bundle is not None]
    for rank, result in analysed:
        _characteristic(story, rank, result, include_calculations)
    if analysed:
        story.append(PageBreak())
        _appendix(story)

    painter = _footer_painter(clip_text(clean_text(title), HEADING_TEXT_LIMIT))
    doc.build(story, onFirstPage=painter, onLaterPages=painter)
    return buf.getvalue()
