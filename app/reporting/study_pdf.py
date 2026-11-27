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
from app.i18n import DEFAULT_LANG, check_lang, has_key, t
from app.i18n.source_text import match_english
from app.reporting.fonts import FONT_BOLD, FONT_REGULAR, register_fonts
from app.reporting.pdf_report import (
    HEADING_TEXT_LIMIT,
    LIMIT_RED_HEX,
    OK_GREEN_HEX,
    _U_BODY,
    _U_H1,
    _U_H2,
    _U_SMALL,
    _U_TABLE_STYLE,
    _U_TITLE,
    _appendix,
    _count,
    _kv_table,
    _marks,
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

#: Title used when :attr:`StudyMeta.title` is None (English; the report takes
#: ``pdf.study.title`` in its own language).
DEFAULT_TITLE = t("pdf.study.title", DEFAULT_LANG)

#: ``StudyStatus.value`` -> English label, worst first (``status.<value>`` in the catalogue).
STATUS_LABELS = {
    value: t(f"status.{value}", DEFAULT_LANG)
    for value in ("failed", "indeterminate", "unstable", "not_capable", "marginal", "capable")
}

#: Keys of every :func:`summary_rows` dict, in column order.
SUMMARY_KEYS = ("rank", "name", "unit", "n", "chart", "stable", "cp", "cpk", "pp", "ppk", "status", "note")

#: One line under the summary table (decision 6), in English (``pdf.study.rounding``).
ROUNDING_NOTE = t("pdf.study.rounding", DEFAULT_LANG, raw="1.3296", shown="1.330", limit="1.33")
#: Shown for a characteristic whose name is empty or only blanks (English; ``pdf.study.unnamed``).
UNNAMED = t("pdf.study.unnamed", DEFAULT_LANG)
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
#: and unit are cut with "…". Per language: the Turkish status names are longer
#: ("Değerlendirilemedi"), so their column takes width from the name and unit.
_SUMMARY_PDF_COLUMNS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
_SUMMARY_WIDTHS_MM = {
    "en": (10, 30, 14, 14, 11, 12, 15, 15, 15, 15, 23),
    "tr": (10, 25, 12, 14, 12, 13, 15, 15, 15, 15, 28),
}
_SUMMARY_FONT_SIZE = 7.5
_SUMMARY_PADDING = 3  # points, left and right
_INDEX_COLUMNS = (6, 7, 8, 9)


@dataclass(frozen=True, slots=True)
class StudyMeta:
    """What the cover says about the study (all optional)."""

    title: Optional[str] = None             # None -> the catalogue's title in the report's language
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


def _shown_name(name: str, lang: str = DEFAULT_LANG) -> str:
    """A name for display: :data:`UNNAMED` (in ``lang``) when it is empty, only blanks,
    or nothing is left of it once cleaned (e.g. only soft hyphens)."""
    return name if clean_text(name).strip() else t("pdf.study.unnamed", lang)


def _dropped_note(k: int, lang: str) -> str:
    return t("pdf.study.dropped.one" if k == 1 else "pdf.study.dropped.many", lang, k=k)


#: Separator of the remarks in a summary note.
_NOTE_SEPARATOR = "; "


def _note(result: "CharacteristicResult") -> str:
    """The failure reason; else left-out subgroups and a small sample (decision F5), joined.

    Written in English (raw value); :func:`summary_table` shows it in its language.
    """
    if _status(result) == "failed":
        return result.outcome.error or ""
    parts = []
    if result.dropped_subgroups:
        parts.append(_dropped_note(len(result.dropped_subgroups), DEFAULT_LANG))
    capability = result.outcome.capability
    if capability is not None and any(
        getattr(w, "code", None) == "small_sample" for w in capability.warnings
    ):
        parts.append(t("pdf.study.small_sample", DEFAULT_LANG, n=result.outcome.n_used))
    return _NOTE_SEPARATOR.join(parts)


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


def _note_in(note: str, lang: str) -> str:
    """The summary's remarks (left-out subgroups, small sample; written in English) in ``lang``."""
    if lang == DEFAULT_LANG:
        return note
    parts = []
    for part in note.split(_NOTE_SEPARATOR):
        for key in ("pdf.study.dropped.one", "pdf.study.dropped.many", "pdf.study.small_sample"):
            params = match_english(key, part)
            if params is not None:
                part = t(key, lang, **params)
                break
        parts.append(part)
    return _NOTE_SEPARATOR.join(parts)


def _index_text(value: object, lang: str = DEFAULT_LANG) -> str:
    """An index with 3 decimals and no thousands separator, as the PDF prints it (F6)."""
    text = _num(value, 3, lang)
    if value is None or isinstance(value, bool) or text in (t("term.na", lang), "NaN", "+inf", "-inf"):
        return text
    return _marks(format(float(value), ".3f"), lang)


def _yes_no(value: Optional[bool], lang: str = DEFAULT_LANG) -> str:
    if value is None:
        return t("term.na", lang)
    return t("pdf.study.yes" if value else "pdf.study.no", lang)


def _status_label(status: str, lang: str = DEFAULT_LANG) -> str:
    key = f"status.{status}"
    return t(key, lang) if has_key(key) else status


def _summary_header(lang: str) -> list[str]:
    def col(name: str) -> str:
        return t(f"pdf.study.col.{name}", lang)

    return ["#", col("name"), col("unit"), "n", col("chart"), col("stable"), "Cp", "Cpk", "Pp",
            "Ppk", col("status"), col("note")]


def summary_table(study: "StudyOutcome", lang: str = DEFAULT_LANG) -> tuple[list[str], list[list[str]]]:
    """The summary as display text: header and one row of strings per characteristic.

    Indices with 3 decimals and no thousands separator, missing values ``n/a``, non-finite ones ``+inf``,
    ``-inf`` or ``NaN``; texts cleaned (line breaks and control characters
    visible) and clipped; an empty name shows as :data:`UNNAMED`. The PDF and
    the console print this same table (the PDF lists the notes under it).

    ``lang`` is the language of the header, the status names, yes/no, "n/a",
    the decimal mark and the remark about left-out subgroups (a failure
    reason is shown as the study wrote it). The raw values of
    :func:`summary_rows` are the same in every language. Raises ``ValueError``
    for an unknown language.
    """
    check_lang(lang)
    rows = []
    for row in summary_rows(study):
        note = str(row["note"])
        if row["status"] != "failed":   # the remark about left-out subgroups, in lang
            note = _note_in(note, lang)
        rows.append([
            str(row["rank"]),
            cell_text(_shown_name(str(row["name"]), lang), lang=lang),
            cell_text(row["unit"], lang=lang),
            t("term.na", lang) if row["n"] is None else str(row["n"]),
            cell_text(row["chart"], lang=lang),
            _yes_no(row["stable"], lang),
            _index_text(row["cp"], lang),
            _index_text(row["cpk"], lang),
            _index_text(row["pp"], lang),
            _index_text(row["ppk"], lang),
            cell_text(_status_label(str(row["status"]), lang), lang=lang),
            cell_text(note, SUMMARY_NOTE_LIMIT, lang=lang),
        ])
    return _summary_header(lang), rows


def _fits(text: str, width: float, font: str, size: float) -> bool:
    return stringWidth(text, font, size) <= width


def _fit_number(value: object, width: float, font: str, size: float,
                lang: str = DEFAULT_LANG) -> str:
    """An index cell that fits its column without cutting a digit (decision 2).

    3 decimals, then fewer decimals (``-2949.123`` -> ``-2949.1`` -> ``-2949``),
    then the exponent form (``3.3e+08``, ``-1e+300``); no thousands separator.
    Missing and non-finite values as in the table (``n/a``, ``+inf``, ``-inf``,
    ``NaN``). When nothing fits, the shortest exponent form (never ``…``).
    In Turkish the decimal mark is the comma (``-2949,1``, ``3,3e+08``).
    """
    if value is None or isinstance(value, bool):
        return _num(value, 3, lang)
    x = float(value)
    if not math.isfinite(x):
        return _num(x, 3, lang)
    candidates = [format(x, f".{d}f") for d in (3, 1, 0)]   # decision 2: 3, then 1, then 0
    candidates += [format(x, spec) for spec in (".3g", ".2g", ".1g", ".0e")]
    candidates = [_marks(c, lang) for c in candidates]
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


def _rounding_note(lang: str) -> str:
    return t("pdf.study.rounding", lang, raw=_num(1.3296, 4, lang), shown=_num(1.33, 3, lang),
             limit=_num(1.33, 2, lang))


def _summary_flowable(study: "StudyOutcome", lang: str = DEFAULT_LANG) -> list:
    """The summary table (one plain line per cell, fitted to its column) and the notes under it."""
    header, rows = summary_table(study, lang)
    raw = summary_rows(study)
    widths = [w * mm for w in _SUMMARY_WIDTHS_MM.get(lang, _SUMMARY_WIDTHS_MM[DEFAULT_LANG])]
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
                cells.append(_fit_number(raw_row[keys[c - 6]], room, font, size, lang))
            elif c in (0, 3) and raw_row["rank" if c == 0 else "n"] is not None:
                text, cell_size = _whole_number(raw_row["rank" if c == 0 else "n"], room, font, size)
                cells.append(text)
                if cell_size != size:
                    shrink.append((k, r, cell_size))
            elif c == 3:
                cells.append(t("term.na", lang))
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
    out: list = [table.with_note(_p(_rounding_note(lang), _U_SMALL), 1 * mm)]
    # Notes for analysed characteristics (failure reasons are in "Not analysed").
    noted = [(row, raw_row) for row, raw_row in zip(rows, raw)
             if raw_row["note"] and raw_row["status"] != "failed"]
    if noted:
        out.append(Spacer(1, 2 * mm))
        shown, hidden = budgeted([f"{row[0]}. {row[1]}: {row[11]}" for row, _ in noted],
                                 MAX_LISTED_ITEMS, lang=lang)
        for item in shown:
            out.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
        if hidden:
            out.append(_p(t("pdf.study.more.notes", lang, n=_count(hidden, lang)), _U_SMALL))
    return out


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------
def _title(meta: StudyMeta, lang: str = DEFAULT_LANG) -> str:
    """The title, or the catalogue's title in ``lang`` when it is None or nothing is left of
    it once cleaned."""
    if meta.title is None or not clean_text(meta.title).strip():
        return t("pdf.study.title", lang)
    return str(meta.title)


def _given(value: object) -> bool:
    """Whether a cover field has something to show (not None, not blank once cleaned)."""
    return value is not None and bool(clean_text(value).strip())


def _bullets(story: list, items: Sequence[str], limit: int, what: str,
             lang: str = DEFAULT_LANG) -> None:
    """One small paragraph per item (cleaned, clipped, escaped).

    At most :data:`MAX_LISTED_ITEMS` items and ``LIST_TEXT_BUDGET``
    characters; the rest is counted ("… and N more"). ``what`` names the
    items (``notes``, ``columns``, ``characteristics``).
    """
    shown, hidden = budgeted(items, MAX_LISTED_ITEMS, per_item=limit, lang=lang)
    for item in shown:
        story.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
    if hidden > 0:
        story.append(_p(t(f"pdf.study.more.{what}", lang, n=_count(hidden, lang)), _U_SMALL))


def _cover(story: list, study: "StudyOutcome", meta: StudyMeta, n_warnings: int,
           lang: str = DEFAULT_LANG) -> None:
    story.append(Spacer(1, 6 * mm))
    story.append(_p(para_text(_title(meta, lang), HEADING_TEXT_LIMIT, lang=lang), _U_TITLE))
    story.append(Spacer(1, 3 * mm))
    timestamp = (
        meta.timestamp if meta.timestamp is not None
        else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )
    rows: list[tuple[str, object]] = [
        (t(key, lang), value) for key, value in (
            ("pdf.study.part_id", meta.part_id),
            ("pdf.study.customer", meta.customer),
            ("pdf.study.prepared_by", meta.prepared_by),
            ("pdf.cover.generated", timestamp),
            ("pdf.study.source_file", study.source_name or None),
        ) if _given(value)
    ]
    rows.append((t("pdf.study.characteristics", lang), len(study.results)))
    counts = {value: 0 for value in STATUS_LABELS}
    for r in study.results:
        counts[_status(r)] = counts.get(_status(r), 0) + 1
    rows += [(_status_label(value, lang), count) for value, count in counts.items()]
    if study.unspecified_columns:
        rows.append((t("pdf.study.unspecified", lang), len(study.unspecified_columns)))
    if n_warnings:
        rows.append((t("pdf.study.loader_notes", lang), n_warnings))
    story.append(_kv_table(rows, lang=lang))
    if meta.notes:
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<b>{t('pdf.study.notes_h', lang)}</b>", _U_H2))
        story.append(_p(para_text(meta.notes, lang=lang), _U_BODY))
    if not study.ok and study.error:
        story.append(Spacer(1, 3 * mm))
        story.append(_p(f"<font color='{LIMIT_RED_HEX}'>{para_text(study.error, lang=lang)}</font>",
                        _U_BODY))


def _not_analysed(story: list, study: "StudyOutcome", lang: str = DEFAULT_LANG) -> None:
    failed = [study.results[i] for i in study.ranked if _status(study.results[i]) == "failed"]
    if not failed and not study.unspecified_columns:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p(t("pdf.study.not_analysed_h", lang), _U_H1))
    if failed:
        story.append(_p(t("pdf.study.failed_intro", lang), _U_BODY))
        reasons, hidden = budgeted(
            [r.outcome.error or t("pdf.study.no_reason", lang) for r in failed], MAX_LISTED_ITEMS,
            lang=lang)
        for r, reason in zip(failed, reasons):
            name = cell_text(_shown_name(_name(r), lang), HEADING_TEXT_LIMIT, lang=lang)
            story.append(_p(f"• <b>{_xml_escape(name)}</b> — {_xml_escape(reason)}", _U_SMALL))
        if hidden > 0:
            story.append(_p(t("pdf.study.more.characteristics", lang, n=_count(hidden, lang)),
                            _U_SMALL))
    if study.unspecified_columns:
        story.append(Spacer(1, 2 * mm))
        story.append(_p(t("pdf.study.unspecified_intro", lang), _U_BODY))
        _bullets(story, list(study.unspecified_columns), HEADING_TEXT_LIMIT, "columns", lang)


def listed_warnings(warnings: Sequence[str], lang: str = DEFAULT_LANG) -> tuple[list[str], int]:
    """The loader notes the report lists (cleaned, clipped), and how many it leaves out.

    The one place the cut is made: at most :data:`MAX_LISTED_ITEMS` notes and
    ``LIST_TEXT_BUDGET`` characters, taken from the start of the list (the
    loader puts the most important first). The console uses it to say whether
    the report has the notes it does not print. ``lang`` is the language of the
    clipping mark.
    """
    return budgeted([str(w) for w in warnings], MAX_LISTED_ITEMS, per_item=WARNING_TEXT_LIMIT,
                    lang=lang)


def _warnings(story: list, warnings: Sequence[str], lang: str = DEFAULT_LANG) -> None:
    if not warnings:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p(t("pdf.study.loader_notes", lang), _U_H1))
    story.append(_p(t("pdf.study.loader_intro", lang), _U_SMALL))
    shown, hidden = listed_warnings(warnings, lang)
    for item in shown:
        story.append(_p(f"• {_xml_escape(item)}", _U_SMALL))
    if hidden > 0:
        story.append(_p(t("pdf.study.more.notes", lang, n=_count(hidden, lang)), _U_SMALL))


def _characteristic(
    story: list, rank: int, result: "CharacteristicResult", include_calculations: bool,
    lang: str = DEFAULT_LANG,
) -> None:
    unit = clean_text(result.spec.unit).strip() if result.spec.unit is not None else ""
    heading = para_text(_shown_name(_name(result), lang), HEADING_TEXT_LIMIT, lang=lang)
    if unit:
        heading += f" ({para_text(unit, HEADING_TEXT_LIMIT, lang=lang)})"
    story.append(PageBreak())
    story.append(_p(f"{rank}. {heading}", _U_H1))
    status = _status(result)
    label = para_text(_status_label(status, lang), HEADING_TEXT_LIMIT, lang=lang)
    colour = _STATUS_COLOURS.get(status)
    shown = f"<font color='{colour}'>{label}</font>" if colour else label
    story.append(_p(f"<b>{t('pdf.study.status', lang)}</b> {shown}", _U_BODY))
    outcome = result.outcome
    if outcome.interpretation is not None:
        story.append(_p(para_text(outcome.interpretation.headline, lang=lang), _U_BODY))
    story.append(Spacer(1, 3 * mm))
    derivations = ()
    if include_calculations and outcome.capability is not None:
        derivations = capability_derivations(
            outcome.capability, outcome.within_estimator_used, outcome.within_detail
        )
    story.extend(characteristic_story(
        result.bundle, outcome.chart_models, derivations=derivations, include_appendix=False,
        max_exclusion_notes=STUDY_MAX_EXCLUSION_NOTES, lang=lang,
    ))


def _footer_painter(title: str, lang: str = DEFAULT_LANG):
    text_width = _FRAME_WIDTH - 25 * mm

    def paint(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.drawString(_MARGIN_X, 9 * mm, fit_width(title, text_width))
        canvas.drawRightString(_PAGE_WIDTH - _MARGIN_X, 9 * mm, t("pdf.study.page", lang, n=doc.page))
        canvas.restoreState()

    return paint


def build_study_pdf_bytes(
    study: "StudyOutcome",
    meta: StudyMeta = StudyMeta(),
    *,
    include_calculations: bool = False,
    warnings: Sequence[str] = (),
    lang: Optional[str] = None,
) -> bytes:
    """The study report as PDF bytes.

    ``warnings`` are the file loader's notes (``StudyInput.warnings``); the
    study outcome does not carry them, so the caller passes them here. They are
    listed after the "Not analysed" section, each cleaned and clipped to
    :data:`WARNING_TEXT_LIMIT` characters, at most :data:`MAX_LISTED_ITEMS`.
    ``include_calculations`` adds each characteristic's calculations table.
    Works for any study, including one where nothing could be analysed.

    ``lang`` is the report's language; ``None`` takes the study's own
    (``study.lang``, the language its texts were made in). A ``lang`` other
    than the study's raises ``ValueError`` (the report would mix two
    languages), as does an unknown language. The loader's notes are printed
    as given.
    """
    study_lang = getattr(study, "lang", DEFAULT_LANG)
    if lang is None:
        lang = study_lang
    check_lang(lang)
    if lang != study_lang:
        raise ValueError(
            f"The report language {lang!r} differs from the study's language {study_lang!r}; "
            "run the study with StudyOptions(lang=...) in the report's language."
        )
    register_fonts()
    title = _title(meta, lang)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=_MARGIN_X,
        rightMargin=_MARGIN_X,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=cell_text(title, HEADING_TEXT_LIMIT, lang=lang),
        author="SPC / Process Capability Analyzer",
        initialFontName=FONT_REGULAR,
    )
    warnings = [str(w) for w in warnings]
    story: list = []
    _cover(story, study, meta, len(warnings), lang)
    story.append(Spacer(1, 5 * mm))
    story.append(_p(t("pdf.study.summary_h", lang), _U_H1))
    story.append(_p(t("pdf.study.summary_note", lang), _U_SMALL))
    story.append(Spacer(1, 2 * mm))
    story.extend(_summary_flowable(study, lang))
    _not_analysed(story, study, lang)
    _warnings(story, warnings, lang)

    analysed = [(rank, study.results[i]) for rank, i in enumerate(study.ranked, start=1)
                if study.results[i].bundle is not None]
    for rank, result in analysed:
        _characteristic(story, rank, result, include_calculations, lang)
    if analysed:
        story.append(PageBreak())
        _appendix(story, lang=lang)

    painter = _footer_painter(clip_text(clean_text(title), HEADING_TEXT_LIMIT, lang), lang)
    doc.build(story, onFirstPage=painter, onLaterPages=painter)
    return buf.getvalue()
