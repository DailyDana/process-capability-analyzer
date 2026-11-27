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
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional, Sequence

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer, Table

from app.explain.derivations import capability_derivations
from app.reporting.fonts import FONT_BOLD, FONT_REGULAR, register_fonts
from app.reporting.pdf_report import (
    CELL_TEXT_LIMIT,
    HEADING_TEXT_LIMIT,
    NA,
    _LIMIT_RED,
    _OK_GREEN,
    _U_BODY,
    _U_CELL,
    _U_H1,
    _U_H2,
    _U_SMALL,
    _U_TABLE_STYLE,
    _U_TITLE,
    _appendix,
    _kv_table,
    _num,
    _p,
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
    "StudyMeta",
    "summary_rows",
    "summary_table",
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

#: Longest note in the summary table (the full reason is in "Not analysed").
SUMMARY_NOTE_LIMIT = 80
#: Longest single loader warning printed.
WARNING_TEXT_LIMIT = 1000
#: Most failed characteristics, unspecified columns or warnings listed one by one.
MAX_LISTED_ITEMS = 200

#: Status colour in the summary table (existing report colours only; others plain).
_STATUS_COLOURS = {
    "failed": _LIMIT_RED,
    "unstable": _LIMIT_RED,
    "not_capable": _LIMIT_RED,
    "capable": _OK_GREEN,
}

_PAGE_WIDTH, _PAGE_HEIGHT = A4
_MARGIN_X = 18 * mm
_FRAME_WIDTH = _PAGE_WIDTH - 2 * _MARGIN_X
#: Summary column widths (mm); they add up to the frame width (174 mm).
_SUMMARY_WIDTHS_MM = (6, 34, 13, 9, 11, 11, 12, 12, 12, 12, 24, 18)
_CELL_PADDING = 10  # left + right padding of the report table style, points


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
    return str(result.spec.name).strip()


def _note(result: "CharacteristicResult") -> str:
    if _status(result) == "failed":
        return result.outcome.error or ""
    if result.dropped_subgroups:
        k = len(result.dropped_subgroups)
        return f"{k} incomplete subgroup{'s' if k != 1 else ''} left out"
    return ""


def summary_rows(study: "StudyOutcome") -> list[dict[str, object]]:
    """One dict per characteristic in the study's ranked order (worst first).

    Raw, language-independent values: ``rank`` (1-based position), ``name``,
    ``unit`` (``""`` if none), ``n`` (observations analysed), ``chart`` (the
    report's chart label, ``""`` when not analysed), ``stable`` (None when not
    assessed), ``cp``/``cpk``/``pp``/``ppk`` (unformatted floats or None),
    ``status`` (``StudyStatus.value``) and ``note`` (the failure reason, a
    remark about left-out subgroups, or ``""``). Texts are as given, not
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


def _yes_no(value: Optional[bool]) -> str:
    return NA if value is None else ("yes" if value else "no")


def summary_table(study: "StudyOutcome") -> tuple[list[str], list[list[str]]]:
    """The summary as display text: header and one row of strings per characteristic.

    Indices with 3 decimals, missing values ``n/a``, non-finite ones ``+inf``,
    ``-inf`` or ``NaN``; texts cleaned (line breaks and control characters
    visible) and clipped. The PDF and the console print this same table.
    """
    rows = []
    for row in summary_rows(study):
        rows.append([
            str(row["rank"]),
            cell_text(row["name"]),
            cell_text(row["unit"]),
            NA if row["n"] is None else str(row["n"]),
            str(row["chart"]),
            _yes_no(row["stable"]),
            _num(row["cp"], 3),
            _num(row["cpk"], 3),
            _num(row["pp"], 3),
            _num(row["ppk"], 3),
            STATUS_LABELS.get(str(row["status"]), str(row["status"])),
            cell_text(row["note"], SUMMARY_NOTE_LIMIT),
        ])
    return list(_SUMMARY_HEADER), rows


def _summary_flowable(study: "StudyOutcome") -> Table:
    header, rows = summary_table(study)
    statuses = [str(r["status"]) for r in summary_rows(study)]
    widths = [w * mm for w in _SUMMARY_WIDTHS_MM]
    name_w, unit_w = widths[1] - _CELL_PADDING, widths[2] - _CELL_PADDING
    data: list[list[object]] = [header]
    for row in rows:
        cells: list[object] = list(row)
        # Name and unit stay plain cells (one line, cut with "…" to the column;
        # the full name heads the characteristic's own section).
        cells[1] = fit_width(row[1], name_w)
        cells[2] = fit_width(row[2], unit_w)
        cells[11] = _p(para_text(row[11], CELL_TEXT_LIMIT), _U_CELL) if row[11] else ""
        data.append(cells)
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(_U_TABLE_STYLE)
    for i, status in enumerate(statuses, start=1):
        colour = _STATUS_COLOURS.get(status)
        if colour is not None:
            table.setStyle([("TEXTCOLOR", (10, i), (10, i), colour),
                            ("FONTNAME", (10, i), (10, i), FONT_BOLD)])
    return table


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------
def _title(meta: StudyMeta) -> str:
    return DEFAULT_TITLE if meta.title is None else str(meta.title)


def _bullets(story: list, items: Sequence[str], limit: int, what: str) -> None:
    """One small paragraph per item (cleaned, clipped, escaped), at most MAX_LISTED_ITEMS."""
    for item in items[:MAX_LISTED_ITEMS]:
        story.append(_p(f"• {para_text(item, limit)}", _U_SMALL))
    hidden = len(items) - MAX_LISTED_ITEMS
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
        ) if value is not None
    ]
    rows.append(("Characteristics", len(study.results)))
    counts = {value: 0 for value in STATUS_LABELS}
    for r in study.results:
        counts[_status(r)] = counts.get(_status(r), 0) + 1
    rows += [(STATUS_LABELS[value], counts[value]) for value in STATUS_LABELS]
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
        story.append(_p(f"<font color='#B00020'>{para_text(study.error)}</font>", _U_BODY))


def _not_analysed(story: list, study: "StudyOutcome") -> None:
    failed = [study.results[i] for i in study.ranked if _status(study.results[i]) == "failed"]
    if not failed and not study.unspecified_columns:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Not analysed", _U_H1))
    if failed:
        story.append(_p(
            "These characteristics have a specification but could not be analysed:", _U_BODY))
        for r in failed[:MAX_LISTED_ITEMS]:
            story.append(_p(
                f"• <b>{para_text(_name(r), HEADING_TEXT_LIMIT)}</b> — "
                f"{para_text(r.outcome.error or 'No reason was given.')}",
                _U_SMALL))
        hidden = len(failed) - MAX_LISTED_ITEMS
        if hidden > 0:
            story.append(_p(f"… and {hidden:,} more characteristics not listed.", _U_SMALL))
    if study.unspecified_columns:
        story.append(Spacer(1, 2 * mm))
        story.append(_p(
            "These data columns have no row in the specification table and were not analysed:",
            _U_BODY))
        _bullets(story, list(study.unspecified_columns), HEADING_TEXT_LIMIT, "columns")


def _warnings(story: list, warnings: Sequence[str]) -> None:
    if not warnings:
        return
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Notes from reading the files", _U_H1))
    story.append(_p(
        "What the loader noticed in the data and specification files "
        "(values it could not read with certainty, ignored columns, rows with errors).",
        _U_SMALL))
    _bullets(story, list(warnings), WARNING_TEXT_LIMIT, "notes")


def _characteristic(
    story: list, rank: int, result: "CharacteristicResult", include_calculations: bool
) -> None:
    unit = clean_text(result.spec.unit).strip() if result.spec.unit is not None else ""
    heading = para_text(_name(result), HEADING_TEXT_LIMIT)
    if unit:
        heading += f" ({para_text(unit, HEADING_TEXT_LIMIT)})"
    story.append(PageBreak())
    story.append(_p(f"{rank}. {heading}", _U_H1))
    status = _status(result)
    label = STATUS_LABELS.get(status, status)
    colour = {"capable": "#2C7A2C", "failed": "#B00020", "unstable": "#B00020",
              "not_capable": "#B00020"}.get(status)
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
    story.append(_summary_flowable(study))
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
