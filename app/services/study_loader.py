"""Load a capability study from a customer's files.

A study is a wide measurement table (one column per characteristic) plus a
specification table (one row per characteristic). Both come from files the
customer sent, so everything here treats the input as untrusted and untidy:
decimal commas, semicolon separators, blank rows, broken cells, missing
columns. The loader never raises for such input; it returns a
:class:`StudyInput` whose ``error`` says what is wrong in plain language.

The rule behind the number handling: the loader never changes a number it is
not sure about. When a text cell may be read in two ways it is either left as
text (the cleaning layer then excludes it with a note) or read one way and a
warning says so.

Nothing in a file is ever evaluated. Cells are read as values (an Excel
formula is read as the value Excel last stored for it), the file name is only
ever echoed as text, and a file is never opened as a path.

The result feeds :func:`app.services.study.run_study`.

Where a problem concerns one characteristic only (a bad limit, an unknown
chart name), the row becomes a :class:`CharacteristicSpec` with ``error`` set,
so ``run_study`` reports that characteristic as failed and the others go on.
Duplicate names, unknown data columns and the like are left to ``run_study``.
Row numbers in messages are the physical row numbers of the file or sheet.
"""

from __future__ import annotations

import csv
import io
import math
import numbers
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Optional

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from app.services.analysis import ChartKind, make_spec
from app.services.study import CharacteristicSpec

__all__ = ["StudyInput", "read_table", "parse_specs", "load_study"]

#: Largest accepted upload, and largest accepted size of an Excel file once unzipped.
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UNZIPPED_BYTES = 400 * 1024 * 1024
#: Largest accepted table, in cells (padding cells of a sparse sheet included),
#: in rows and in columns. Checked while reading, not after.
MAX_CELLS = 10_000_000
MAX_ROWS = 1_048_576
MAX_COLUMNS = 2_000

_EXCEL_EXTENSIONS = (".xlsx", ".xlsm")
_TEXT_EXTENSIONS = (".csv", ".txt", ".tsv")

_SIGNS = "+-−"                      # plus, minus, Unicode minus
_UNSIGNED = r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
#: A number written with a decimal comma ("12,5"); thousands separators do not match.
_DECIMAL_COMMA = re.compile(r"^\s*[+\-−]?\d+,\d+\s*$")
#: ... with exactly three digits after the comma: could be a thousands separator.
_COMMA_THREE = re.compile(r"^\s*[+\-−]?[1-9]\d{0,2},\d{3}\s*$")
#: ... a decimal point followed by exactly three digits (in a ';' or tab file).
_DOT_THREE = re.compile(r"^\s*[+\-−]?[1-9]\d{0,2}\.\d{3}\s*$")
_UNSIGNED_NUMBER = re.compile(_UNSIGNED)
_DIGITS_ONLY = re.compile(r"^[+\-−]?\d+$")
_QUOTED = re.compile(r'"[^"]*"')
_BRACKET_SUFFIX = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*$")


@dataclass(frozen=True, slots=True)
class StudyInput:
    """A study read from files: the data, the specifications and what to tell the user.

    ``ok`` is False when the study cannot be run at all (a file or sheet could
    not be read, the specification table has no characteristic column or no
    rows). Problems with single characteristics are in ``specs`` (``error``)
    and repeated in ``warnings``.
    """

    ok: bool
    error: str = ""
    frame: Optional[pd.DataFrame] = None
    specs: tuple[CharacteristicSpec, ...] = ()
    warnings: tuple[str, ...] = ()
    source_name: str = ""


@dataclass(slots=True)
class _Grid:
    """Cells as read, before they become a table.

    ``numbers`` holds the physical row number (1-based, as the customer sees it
    in the file or sheet) of each row. ``delimiter`` is the separator of a text
    file (``None`` for a single column, and for Excel).
    """

    rows: list[list[Any]]
    numbers: list[int]
    is_text: bool = False
    delimiter: Optional[str] = None
    notes: list[str] = field(default_factory=list)

    @property
    def decimal_comma(self) -> bool:
        """Whether a text cell like ``12,5`` may be read as a number.

        Not in a comma-separated file: there the comma is the separator, a
        quoted ``"1,002"`` is far more likely a thousands separator.
        """
        return not (self.is_text and self.delimiter == ",")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _is_blank(value: Any) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def _name_text(value: Any) -> str:
    """A header or characteristic name as text; ``1.0`` reads as ``"1"``."""
    if _is_blank(value):
        return ""
    if isinstance(value, numbers.Real) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number) and number == int(number):
            return str(int(number))
    return str(value).strip()


def _fold(text: str) -> str:
    """Header key: ``İ``/``I``/``ı`` become ``i``, lower case, only letters and digits stay."""
    text = unicodedata.normalize("NFC", str(text))
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    return "".join(ch for ch in text if ch.isalnum())


def _name_key(value: Any) -> str:
    """A characteristic or column name for matching: NFC (a decomposed ``ç`` is ``ç``), stripped."""
    return unicodedata.normalize("NFC", str(value)).strip()


# ---------------------------------------------------------------------------
# Units (decisions F1 and F2)
# ---------------------------------------------------------------------------
#: Words a unit row under the header may hold (compared case-folded, so ``MM`` is ``mm``
#: and the micro sign is the Greek mu). A cell is a unit when every word of it is
#: one of these, an exponent allowed (``mm²``, ``N·m``, ``Ra µm``, ``°C``, ``%``).
_UNIT_WORDS = frozenset(word.casefold() for word in (
    "m", "dm", "cm", "mm", "µm", "um", "nm", "km", "in", "inch", "ft", "mil", "thou", "µin",
    "°", "deg", "rad", "mrad", "°c", "°f",
    "g", "kg", "mg", "lb", "oz",
    "n", "kn", "mn", "nm", "lbf", "kgf", "ncm", "nmm",
    "pa", "kpa", "mpa", "gpa", "bar", "mbar", "psi",
    "s", "ms", "µs", "sec", "min", "h", "hz", "khz", "mhz", "rpm",
    "v", "mv", "kv", "ma", "ω", "ohm", "kω", "mω", "w", "kw",
    "hrc", "hrb", "hra", "hb", "hbw", "hv", "hk", "shore",
    "ra", "rz", "rq", "rt", "rmax",
    "%", "‰", "ppm", "l", "ml", "cc",
    "adet", "ad", "pcs", "pc",   # counts (decision K2)
))
_UNIT_SPLIT = re.compile(r"[\s/·⋅*.\-]+")
_UNIT_EXPONENT = "²³¹⁰⁴⁵⁶⁷⁸⁹⁻0123456789^"
#: Longest unit row cell taken as a unit.
_UNIT_TEXT_LIMIT = 16
#: Metric length units and their size in micrometres (decision F2: tolerances are converted
#: between these only).
_LENGTH_IN_UM = {"µm": 1, "um": 1, "mm": 1_000, "cm": 10_000, "m": 1_000_000}


def _unit_text(value: Any) -> str:
    """A unit as written, without one pair of enclosing brackets: ``(mm)`` is ``mm``."""
    text = " ".join(unicodedata.normalize("NFC", str(value)).split())
    if len(text) >= 2 and text[0] + text[-1] in ("()", "[]"):
        text = text[1:-1].strip()
    return text


def _is_unit_text(value: Any) -> bool:
    """Whether a cell is a unit (``mm``, ``µm``, ``HRC``, ``N·m``), not a note or a missing marker."""
    if not isinstance(value, str):
        return False
    text = _unit_text(value)
    if not text or len(text) > _UNIT_TEXT_LIMIT:
        return False
    words = [w for w in _UNIT_SPLIT.split(text) if w]
    return bool(words) and all(w.rstrip(_UNIT_EXPONENT).casefold() in _UNIT_WORDS for w in words)


def _unit_key(unit: str) -> str:
    """A unit for comparison: NFC, the Greek mu as the micro sign, no blanks."""
    return "".join(_unit_text(unit).replace("μ", "µ").split())


def _length_um(unit: str) -> Optional[int]:
    """Size of a metric length unit in micrometres, None for any other unit."""
    return _LENGTH_IN_UM.get(_unit_key(unit).lower())


def _same_unit(a: str, b: str) -> bool:
    """Whether two units are the same (``mm`` and ``MM``, ``µm`` and ``um``); ``Nm`` is not ``nm``."""
    if _unit_key(a) == _unit_key(b):
        return True
    size = _length_um(a)
    return size is not None and size == _length_um(b)


def _extension(filename: str) -> str:
    name = (filename or "").strip().lower()
    for ext in _EXCEL_EXTENSIONS + _TEXT_EXTENSIONS + (".xls",):
        if name.endswith(ext):
            return ext
    return ""


def _unsupported(filename: str) -> ValueError:
    return ValueError(
        f"Unsupported file type '{filename}'. Please use a CSV (.csv/.txt/.tsv) "
        "or Excel (.xlsx/.xlsm) file."
    )


def _find_sheet(names: list[str], wanted: str) -> Optional[str]:
    """A sheet by name, exact first, then ignoring case and surrounding blanks."""
    if wanted in names:
        return wanted
    key = _sheet_key(wanted)
    for name in names:
        if _sheet_key(name) == key:
            return name
    return None


def _sheet_key(name: Any) -> str:
    """A sheet name for matching: NFC, Turkish ``İ``/``I``/``ı`` as ``i`` (the header rule), lower case."""
    text = unicodedata.normalize("NFC", str(name).strip())
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


def _sheet_list(names: list[str]) -> str:
    return ", ".join(f"'{n}'" for n in names) if names else "(none)"


def _size_text(size: int) -> str:
    return f"{size / (1024 * 1024):.1f} MB" if size >= 1024 * 1024 else f"{max(size, 1) / 1024:.1f} KB"


def _parse_plain(text: str) -> Optional[float]:
    """A number with a decimal point (sign ``+``, ``-`` or U+2212 allowed); stricter than ``float``."""
    text = text.strip()
    sign = 1.0
    if text and text[0] in _SIGNS:
        sign = 1.0 if text[0] == "+" else -1.0
        text = text[1:]
    if not _UNSIGNED_NUMBER.fullmatch(text):
        return None
    return sign * float(text)


def _parse_comma(text: str) -> Optional[float]:
    """A number written with a decimal comma, else None."""
    if not _DECIMAL_COMMA.match(text):
        return None
    return _parse_plain(text.strip().replace(",", "."))


# ---------------------------------------------------------------------------
# Reading files into a grid of cells
# ---------------------------------------------------------------------------
def _check_size(raw: bytes, label: str) -> None:
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError(f"{label} could not be read: expected the raw bytes of the file.")
    if len(raw) == 0:
        raise ValueError(f"{label} is empty.")
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(
            f"{label} is too large ({_size_text(len(raw))}); the limit is {_size_text(MAX_FILE_BYTES)}."
        )


def _open_workbook(raw: bytes, label: str, *, formulas: bool = False):
    """A workbook opened read-only, after the size checks.

    Cells are read as the values Excel stored; with ``formulas`` as the
    formulas themselves (only used to find formulas without a stored value).
    """
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            unzipped = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile:
        raise ValueError(
            f"{label} is not a valid Excel workbook (.xlsx/.xlsm). "
            "It may be damaged, password protected or a different kind of file."
        ) from None
    if unzipped > MAX_UNZIPPED_BYTES:
        raise ValueError(f"{label} is too large once unpacked; refusing to open it.")
    try:
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=not formulas)
    except Exception as exc:  # noqa: BLE001 - surfaced as a plain message
        raise ValueError(f"{label} could not be opened as an Excel workbook ({exc}).") from None


def _excel_grid(
    book, sheet: str, label: str, *, formulas: bool = False, typed: bool = False
) -> _Grid:
    """Cells of one sheet, row by row, stopping as soon as a size limit is passed.

    The size the file declares for the sheet (its ``<dimension>``) is not
    trusted: it is reset, so rows come with the length they really have, and
    cells beyond a too small declaration are read too. Every row read counts
    towards the cell limit, and each stored row is trimmed of its trailing
    blanks; the padded size (rows times the widest row) is checked again
    before a table is built, see :func:`_frame_from_grid`.

    With ``formulas`` (a workbook opened with ``formulas=True``) a cell is
    True when it holds a formula (by its cell type, so text that only starts
    with ``=`` is not one) and None otherwise. With ``typed`` an empty text the
    file stores as a formula's result (``=IF(..,"",..)`` saved by Excel) is kept
    as a blank :class:`_StoredText` instead of None, so it is not mistaken for a
    formula without a stored value.
    """
    rows: list[list[Any]] = []
    numbers_: list[int] = []
    total = 0
    try:
        worksheet = book[sheet]
        worksheet.reset_dimensions()
        for number, raw_row in enumerate(
            worksheet.iter_rows(min_row=1, values_only=not (formulas or typed)), 1
        ):
            total += len(raw_row)
            if total > MAX_CELLS:
                raise ValueError(
                    f"{label} is too large: it has more than {MAX_CELLS} cells "
                    "(counting empty ones inside the sheet's used range)."
                )
            if number > MAX_ROWS:
                raise ValueError(f"{label} has more than {MAX_ROWS} rows.")
            if formulas:
                row = [True if getattr(c, "data_type", None) == "f" else None for c in raw_row]
            elif typed:
                row = [
                    (_StoredText("") if getattr(c, "data_type", None) == "str" else None)
                    if _is_blank(c.value) else c.value
                    for c in raw_row
                ]
            else:
                row = [None if _is_blank(v) else v for v in raw_row]
            while row and row[-1] is None:
                row.pop()
            if len(row) > MAX_COLUMNS:
                raise ValueError(f"{label} has more than {MAX_COLUMNS} columns.")
            rows.append(row)
            numbers_.append(number)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Could not read {label}: {exc}") from None
    return _Grid(rows=rows, numbers=numbers_)


class _StoredText(str):
    """An empty text stored in the file as a cell's value: a blank cell, but a stored one."""


class _UnsavedFormula(str):
    """A cell holding a formula whose result is not stored in the file (decision F4).

    Empty text, so everywhere it reads as a blank cell, as before; only the
    limit and tolerance cells of the specification table look for it.
    """


def _mark_unsaved_formulas(grid: _Grid, raw: bytes, sheet: str, label: str) -> None:
    """Mark the blank cells of an Excel grid that hold a formula without a stored value.

    The sheet is read a second time with formulas (only the specification
    sheet, which is small), through the same size checks and limits as the
    first read.
    """
    book = _open_workbook(raw, label, formulas=True)
    try:
        marks = _excel_grid(book, sheet, label, formulas=True)
    finally:
        book.close()
    for i, row in enumerate(marks.rows):
        if i >= len(grid.rows):
            break
        for j, is_formula in enumerate(row):
            if is_formula and (j >= len(grid.rows[i]) or grid.rows[i][j] is None):
                # None: nothing stored (an empty stored text is a _StoredText, see typed)
                grid.rows[i].extend([None] * (j + 1 - len(grid.rows[i])))
                grid.rows[i][j] = _UnsavedFormula("")


def _decode(raw: bytes, label: str) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "cp1254"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(
            f"{label} could not be decoded as text (tried UTF-8 and Windows-1254). "
            "Is it really a CSV file?"
        )
    if "\x00" in text[:8192]:
        raise ValueError(f"{label} does not look like a text file (it contains binary data).")
    return text


def _choose_delimiter(text: str, extension: str) -> Optional[str]:
    """Separator of a text table; ``None`` when it has a single column.

    The first (up to 10) non-empty lines decide: the first candidate (tab,
    ``;``, ``,``) that occurs equally often, at least once, outside quotes on
    each of them. A single-column file of decimal commas therefore stays whole.
    Two corrections: when that rule picks ``,`` but the header line has a tab or
    ``;``, that one wins (``Çap, mm;Boy, mm``, even if a row ends in a stray
    ``;``); and when no candidate fits all lines (a ragged table), the first one
    found in the header is taken. In both, only a separator that a data line has
    too (none: one column, ``Çap, mm`` over plain numbers). A header without any separator means one column.
    """
    if extension == ".tsv":
        return "\t"
    sample = [line for line in text.splitlines() if line.strip(" ")][:10]
    if not sample:
        return None
    unquoted = [_QUOTED.sub("", line) for line in sample]
    chosen: Optional[str] = None
    for candidate in ("\t", ";", ","):
        counts = {line.count(candidate) for line in unquoted}
        if len(counts) == 1 and counts.pop() >= 1:
            chosen = candidate
            break
    if chosen is None or chosen == ",":
        # The first separator of the header that the data lines use as well: one the data
        # never has is part of a header text ("Çap, mm" over one column, "A;1,B,C") (G4).
        data_lines = unquoted[1:]
        for candidate in ("\t", ";", ","):
            if unquoted[0].count(candidate) >= 1 and (
                not data_lines or any(candidate in line for line in data_lines)
            ):
                return candidate
    return chosen


def _text_grid(raw: bytes, extension: str, label: str) -> _Grid:
    text = _decode(raw, label)
    delimiter = _choose_delimiter(text, extension)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter or "\x1f")
    rows: list[list[Any]] = []
    numbers_: list[int] = []
    width: Optional[int] = None
    previous_line = 0
    try:
        for row in reader:
            start_line = previous_line + 1  # a quoted field may span lines: the record starts here
            previous_line = reader.line_num
            cells = [c.strip() or None for c in row]
            if width is None:
                if any(c is not None for c in cells):   # a line of blanks is not the header
                    width = len(cells)
                    if width > MAX_COLUMNS:
                        raise ValueError(f"{label} has more than {MAX_COLUMNS} columns.")
            elif len(cells) > width:
                if any(c is not None for c in cells[width:]):
                    raise ValueError(
                        f"Line {start_line} of {label} has {len(cells)} values but the "
                        f"header has {width}. Check for a separator inside a value that is not "
                        f"in quotes."
                    )
                cells = cells[:width]
            rows.append(cells)  # an empty line stays as a blank row; the ends are trimmed later
            numbers_.append(start_line)
            if len(rows) > MAX_ROWS:
                raise ValueError(f"{label} has more than {MAX_ROWS} rows.")
            if len(rows) * (width or 1) > MAX_CELLS:
                raise ValueError(f"{label} is too large; the limit is {MAX_CELLS} cells.")
    except csv.Error as exc:
        raise ValueError(f"Could not read {label}: {exc}") from None
    grid = _Grid(rows=rows, numbers=numbers_, is_text=True, delimiter=delimiter)
    _note_two_column_digits(grid, label)
    return grid


def _note_two_column_digits(grid: _Grid, label: str) -> None:
    """A two-column comma file of whole numbers may be one column of decimal commas."""
    if grid.delimiter != ",":
        return
    filled = [r for r in grid.rows if any(c is not None for c in r)]
    if not filled or len(filled[0]) != 2 or len(filled) < 2:
        return
    body = [c for r in filled[1:] for c in r if c is not None]
    if body and all(_DIGITS_ONLY.match(c) for c in body):
        grid.notes.append(
            f"{label} was read as a comma-separated file with two columns "
            f"('{filled[0][0]}' and '{filled[0][1]}'). If it is really one column of numbers "
            "with decimal commas, use ';' as the separator or a decimal point."
        )


def _convert_cell(
    value: Any,
    *,
    infer_numbers: bool,
    decimal_comma: bool,
    dot_check: bool,
    seen: dict[str, list],
) -> Any:
    """Data cell: blank -> None; number-like text -> float.

    A decimal comma is read only when ``decimal_comma``; with ``infer_numbers``
    plain numbers in text are read as well. Cells that may be written either
    way (``1,234`` and, with ``dot_check``, ``1.234``) are converted and
    recorded in ``seen`` (with the smallest value read, and the largest number
    that is not ambiguous) for :func:`_ambiguity_warnings`.
    """
    if not isinstance(value, str):
        if isinstance(value, numbers.Real) and not isinstance(value, bool):
            _note_plain(seen, float(value))
        return value
    text = value.strip()
    if not text:
        return None
    if decimal_comma:
        number = _parse_comma(text)
        if number is not None:
            if _COMMA_THREE.match(text):
                entry = seen.setdefault("comma", [0, text, abs(number)])
                entry[0] += 1
                entry[2] = min(entry[2], abs(number))
            else:
                _note_plain(seen, number)
            return number
    if infer_numbers:
        number = _parse_plain(text)
        if number is not None:
            if dot_check and _DOT_THREE.match(text):
                entry = seen.setdefault("dot", [0, text, abs(number)])
                entry[0] += 1
                entry[2] = min(entry[2], abs(number))
            else:
                _note_plain(seen, number)
            return number
    return text


def _note_plain(seen: dict[str, list], number: float) -> None:
    if math.isfinite(number):
        seen["plain_max"] = [max(abs(number), seen.get("plain_max", [0.0])[0])]


#: A number without separator this many times larger than the decimal reading of
#: an ambiguous cell in the same column makes the column contradict itself.
_CONTRADICTION_FACTOR = 100


def _ambiguity_warnings(column: str, seen: dict[str, list]) -> list[str]:
    """One warning per column whose own cells disagree about a separator.

    ``998`` next to ``1,002`` cannot both be right: 1,002 is a thousands
    separator if the column is of magnitude 1000. Three decimals on their own
    (``9,980``, ``25,004``) are ordinary and give no warning.
    """
    out = []
    plain_max = seen.get("plain_max", [0.0])[0]
    if "comma" in seen and plain_max < _CONTRADICTION_FACTOR * seen["comma"][2]:
        seen = {k: v for k, v in seen.items() if k != "comma"}
    if "dot" in seen and plain_max < _CONTRADICTION_FACTOR * seen["dot"][2]:
        seen = {k: v for k, v in seen.items() if k != "dot"}
    if "comma" in seen:
        count, example, _ = seen["comma"]
        number = _parse_comma(example)
        out.append(
            f"Column '{column}': {count} cell(s) with a comma followed by exactly three digits "
            f"(for example '{example}') were read as decimals ({number:g}). If the comma is a "
            "thousands separator, these values are wrong: write the numbers without it."
        )
    if "dot" in seen:
        count, example, _ = seen["dot"]
        out.append(
            f"Column '{column}': {count} cell(s) with a point followed by exactly three digits "
            f"(for example '{example}') were read as decimals ({_parse_plain(example):g}). If the "
            "point is a thousands separator, these values are wrong: write the numbers without it."
        )
    return out


def _frame_from_grid(
    grid: _Grid, label: str, *, convert: bool, infer_numbers: bool
) -> tuple[pd.DataFrame, list[str]]:
    """Table from a grid whose first non-blank row is the header, and warnings.

    Leading and trailing blank rows are dropped; blank rows in between stay (a
    blank row is a missing measurement for every characteristic, in text files
    as in Excel). Columns with neither a header nor any value are dropped. With
    ``convert`` the data cells are converted by :func:`_convert_cell`; header
    text is never converted. The physical row numbers of the data rows are kept
    in ``frame.attrs["row_numbers"]``.
    """
    rows, numbers_ = grid.rows, grid.numbers
    start = 0
    while start < len(rows) and all(_is_blank(c) for c in rows[start]):
        start += 1
    end = len(rows)
    while end > start and all(_is_blank(c) for c in rows[end - 1]):
        end -= 1
    rows, numbers_ = rows[start:end], numbers_[start:end]
    if not rows:
        raise ValueError(f"{label} contains no columns.")
    width = max(len(r) for r in rows)
    if width > MAX_COLUMNS:
        raise ValueError(f"{label} has more than {MAX_COLUMNS} columns.")
    if len(rows) * width > MAX_CELLS:  # checked before the rows are padded to the full width
        raise ValueError(
            f"{label} is too large: {len(rows)} rows by {width} columns is more than "
            f"{MAX_CELLS} cells."
        )
    rows = [list(r) + [None] * (width - len(r)) for r in rows]

    header, body = rows[0], rows[1:]
    keep = [
        j
        for j in range(width)
        if not _is_blank(header[j]) or any(not _is_blank(r[j]) for r in body)
    ]
    if not keep:
        raise ValueError(f"{label} contains no columns.")
    names = [_name_text(header[j]) or f"Unnamed: {j}" for j in keep]
    if not body:
        raise ValueError(f"{label} contains no data rows.")

    warnings = list(grid.notes)
    # a point may be a thousands separator wherever a comma may be a decimal mark
    dot_check = grid.decimal_comma
    columns: dict[int, Any] = {}
    for position, j in enumerate(keep):
        if not convert:
            columns[position] = pd.Series([r[j] for r in body], dtype=object)
            continue
        seen: dict[str, list] = {}
        cells = [
            _convert_cell(
                r[j],
                infer_numbers=infer_numbers,
                decimal_comma=grid.decimal_comma,
                dot_check=dot_check,
                seen=seen,
            )
            for r in body
        ]
        warnings.extend(_ambiguity_warnings(names[position], seen))
        if all(v is None or (isinstance(v, numbers.Real) and not isinstance(v, bool)) for v in cells):
            columns[position] = np.array([np.nan if v is None else v for v in cells], dtype="float64")
        else:
            columns[position] = pd.Series(cells, dtype=object)
    frame = pd.DataFrame(columns)
    frame.columns = names  # duplicates are kept on purpose; run_study reports them
    frame.attrs["row_numbers"] = numbers_[1:]
    frame.attrs["decimal_comma"] = grid.decimal_comma
    return frame, warnings


def _is_reading(value: Any) -> bool:
    return isinstance(value, numbers.Real) and not isinstance(value, bool) and not _is_blank(value)


#: Cells that label a unit row instead of giving a unit (decision K2), folded.
_UNIT_ROW_LABELS = frozenset(("birim", "birimi", "unit", "units"))


def _take_unit_row(
    frame: pd.DataFrame, label: str
) -> tuple[pd.DataFrame, dict[str, str], list[str]]:
    """The data table without a unit row under its header, the units it gave, and warnings.

    Decision F1. Only the first row under the header is looked at. It is a unit
    row when every filled cell of it is a unit (``mm``, ``µm``, ``HRC``; see
    ``_is_unit_text``) and, in each of those columns, the next filled cell is a
    number. Such a row is taken out of the readings (so subgroups start at the
    row after it) with a warning; ``row_numbers`` stay physical. A first row of
    text only that is not a unit row (a note, a second header) stays a data row
    as before, the cleaning excludes it with a note, and a warning says that the
    subgroups counted from it may be shifted. A first row with any number in it
    is ordinary data.
    """
    if len(frame) < 2:
        return frame, {}, []
    first = [frame.iat[0, j] for j in range(frame.shape[1])]
    filled = [(j, v) for j, v in enumerate(first) if not _is_blank(v)]
    if not filled or any(not isinstance(v, str) for _, v in filled):
        return frame, {}, []
    numbers_ = frame.attrs.get("row_numbers")
    physical = numbers_[0] if isinstance(numbers_, list) and numbers_ else 2

    def next_is_reading(j: int) -> bool:
        for value in frame.iloc[1:, j].tolist():
            if not _is_blank(value):
                return _is_reading(value)
        return False

    # A cell that only labels the row ("Birim | mm") is not a unit of its column (K2).
    labelled = [(j, v) for j, v in filled if _fold(v) not in _UNIT_ROW_LABELS]
    if not labelled or not all(_is_unit_text(v) and next_is_reading(j) for j, v in labelled):
        example = str(filled[0][1]).strip()
        if len(example) > 40:
            example = example[:40] + "…"
        return frame, {}, [
            f"Row {physical} of {label}, the first row under the header, holds only text "
            f"(for example '{example}') and no measurements. It was read as a data row, so "
            "subgroups of consecutive rows are counted from it; if it is not a measurement row "
            "(a note or a second header row), delete it, or every subgroup after it is shifted "
            "by one row."
        ]
    columns: dict[int, Any] = {}
    for j in range(frame.shape[1]):
        cells = frame.iloc[1:, j].tolist()
        if all(_is_blank(v) or _is_reading(v) for v in cells):
            columns[j] = np.array([np.nan if _is_blank(v) else v for v in cells], dtype="float64")
        else:
            columns[j] = pd.Series(cells, dtype=object)
    body = pd.DataFrame(columns)
    body.columns = frame.columns
    body.attrs = dict(frame.attrs)
    if isinstance(numbers_, list):
        body.attrs["row_numbers"] = numbers_[1:]
    units = {_name_key(frame.columns[j]): _unit_text(v) for j, v in labelled}
    shown = ", ".join(f"'{frame.columns[j]}': {_unit_text(v)}" for j, v in labelled[:5])
    if len(labelled) > 5:
        shown += f" and {len(labelled) - 5} more"
    return body, units, [
        f"Row {physical} of {label} was read as a unit row ({shown}), not as measurements; "
        "the subgroups start at the row after it."
    ]


def _read_grid(
    raw: bytes,
    filename: str,
    label: str,
    *,
    sheet: Optional[str],
) -> _Grid:
    extension = _extension(filename)
    if extension == ".xls":
        raise ValueError(
            f"{label} is an old Excel file (.xls), which is not supported. "
            "Save it as .xlsx or CSV and upload that."
        )
    if extension in _TEXT_EXTENSIONS:
        _check_size(raw, label)
        return _text_grid(raw, extension, label)
    if extension in _EXCEL_EXTENSIONS:
        _check_size(raw, label)
        book = _open_workbook(raw, label)
        try:
            names = [str(n) for n in book.sheetnames]
            chosen = names[0] if sheet is None and names else _find_sheet(names, sheet or "")
            if chosen is None:
                raise ValueError(
                    f"Sheet '{sheet}' was not found in {label}. "
                    f"Available sheets: {_sheet_list(names)}."
                )
            return _excel_grid(book, chosen, f"sheet '{chosen}' of {label}")
        finally:
            book.close()
    raise _unsupported(filename)


# ---------------------------------------------------------------------------
# Public: measurement table
# ---------------------------------------------------------------------------
def read_table(data: bytes, filename: str, *, sheet: Optional[str] = None) -> pd.DataFrame:
    """Read a CSV/TXT/TSV or Excel (.xlsx/.xlsm) file into a table of raw cells.

    Text files: the separator is found from the first lines (tab, ``;`` or
    ``,``; no separator at all means a single column), the encoding is UTF-8
    (with or without BOM), else Windows-1254. Column names are stripped.
    Numbers written as text with a decimal comma (``12,5``) become numbers,
    except in a comma-separated file, where such a cell stays text. Blank lines
    between data lines stay as blank rows. Excel: the first sheet unless
    ``sheet`` names another one (case-insensitive).

    Raises ``ValueError`` with a plain message for anything unreadable.
    """
    label = f"'{filename}'"
    grid = _read_grid(data, filename, label, sheet=sheet)
    frame, _ = _frame_from_grid(grid, label, convert=True, infer_numbers=True)
    return frame


# ---------------------------------------------------------------------------
# Public: specification table
# ---------------------------------------------------------------------------
_HEADER_ALIASES = {
    "characteristic": (
        "characteristic", "karakteristik", "ozellik", "özellik", "name", "ad", "olcu", "ölçü",
    ),
    "lsl": ("lsl", "asl", "altlimit", "altspesifikasyonlimiti", "min"),
    "usl": (
        "usl", "üsl", "ustlimit", "üstlimit", "ustspesifikasyonlimiti", "üstspesifikasyonlimiti",
        "max",
    ),
    "nominal": ("nominal", "hedef", "target"),
    "unit": ("unit", "birim"),
    "subgroup_size": ("subgroupsize", "n", "altgrup", "altgrupbuyuklugu", "altgrupbüyüklüğü"),
    "chart": ("chart", "kart", "grafik"),
    "tol_plus": (
        "usttolerans", "üsttolerans", "usttol", "üsttol", "artitolerans", "tolplus",
        "uppertol", "uppertolerance", "tolupper",
    ),
    "tol_minus": (
        "alttolerans", "alttol", "eksitolerans", "tolminus",
        "lowertol", "lowertolerance", "tollower",
    ),
    "tol": ("tolerans", "tolerance", "tol"),
}
_HEADER_MAP = {_fold(alias): key for key, aliases in _HEADER_ALIASES.items() for alias in aliases}
_TOLERANCE_KEYS = ("tol", "tol_plus", "tol_minus")

_CHART_ALIASES = {
    "xbarr": ChartKind.XBAR_R,
    "xr": ChartKind.XBAR_R,
    "xbars": ChartKind.XBAR_S,
    "xs": ChartKind.XBAR_S,
    "imr": ChartKind.IMR,
}


#: Dash-like characters in a header, all read as a minus (decisions 25 and 31): hyphen-minus,
#: hyphen, non-breaking hyphen, figure dash, en dash, em dash, minus sign, small and
#: full-width hyphen-minus, superscript and subscript minus, heavy minus sign.
_HEADER_MINUS = frozenset(map(chr, (
    0x2D, 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212, 0xFE63, 0xFF0D, 0x207B, 0x208B, 0x2796,
)))
#: Plus-like characters (decision 31): plus, full-width and small plus, superscript and
#: subscript plus, heavy plus sign.
_HEADER_PLUS = frozenset(map(chr, (0x2B, 0xFF0B, 0xFE62, 0x207A, 0x208A, 0x2795)))
#: Longest header that is mapped at all (decision 30); a longer one is ignored with a
#: warning before any regular expression runs on it.
MAX_HEADER_LENGTH = 256
_BRACKET_GROUP = re.compile(r"[(\[]([^()\[\]]*)[)\]]")
_WORD = re.compile(r"[^\W_]+")
_TOLERANCE_WORDS = ("tolerance", "tolerans", "tol")
_UPPER_WORDS = ("upper", "plus", "arti", "üst", "ust")
_LOWER_WORDS = ("lower", "minus", "eksi", "alt")
#: Words that make a tolerance header mean a limit, a total band or a one-sided
#: tolerance rather than a symmetric deviation (decision 28, folded with ``_fold``,
#: so ``ı`` is ``i`` but ``ğ`` stays): such a header is not recognised. Long and
#: plural forms are listed too; ``sided`` is ``one-sided`` and ``two-sided``.
_UNSURE_WORDS = frozenset((
    "max", "maks", "maximum", "maksimum", "min", "minimum",
    "limit", "limiti", "limits", "limitler", "sinir", "siniri", "sinirlar", "sinirlari",
    "total", "toplam", "range", "aralik", "araliği",
    "unilateral", "sided",
))
#: Turkish "tek taraflı" / "tek yönlü" (one-sided); ``text`` is already folded (``ı`` as ``i``).
_ONE_SIDED_TR = re.compile(r"\btek[\s\-]*(?:tarafl[ıi]|y[öo]nl[üu])")
#: ``min`` that is part of a unit, not a word for a lower limit: ``1/min``, ``m/min``,
#: ``N·min`` (after a slash or a product sign), ``min-1``, ``min^-1``, ``min⁻¹``.
_MIN_IN_UNIT = re.compile(
    r"(?<=[/\u00b7\u22c5*\u00d7])\s*min\b|\bmin\^?[-\u2212\u207b][1\u00b9](?!\d)"
)
#: Two signed numbers in one bracket, ``(+0/-0.2)``: the header holds values, not a name.
_SIGNED_PAIR = re.compile(
    r"[+\uff0b\ufe62]\s*\d.*[-\u2010-\u2015\u2212\uff0d\ufe63]\s*\d"
    r"|[-\u2010-\u2015\u2212\uff0d\ufe63]\s*\d.*[+\uff0b\ufe62]\s*\d"
)
#: A tolerance name once folded: an optional side word, the tolerance word, an optional side word.
_TOLERANCE_NAME = re.compile(
    "^({0})?({1})({0})?$".format("|".join(_UPPER_WORDS + _LOWER_WORDS), "|".join(_TOLERANCE_WORDS))
)


#: Words in brackets that make an ``N`` header a row number, not a subgroup size (G2).
_SEQUENCE_WORDS = frozenset(_fold(w) for w in (
    "sıra", "sira", "sıra no", "no", "nr", "numara", "number", "num", "seq", "sequence",
    "index", "order", "id",
))


class HeaderMatch(NamedTuple):
    """What a specification header is; see ``_classify_header``."""

    key: Optional[str]
    conflict: bool = False          # a side word against the signs; the word was followed
    dash_before_unit: bool = False  # "Tolerance – (mm)": read as tol_minus, may be a separator
    too_long: bool = False          # longer than MAX_HEADER_LENGTH, not mapped


def _side_of_word(word: Optional[str]) -> Optional[str]:
    if word in _UPPER_WORDS:
        return "tol_plus"
    if word in _LOWER_WORDS:
        return "tol_minus"
    return None


def _lower_header(raw: Any) -> str:
    """A header in lower case, Turkish ``İ``/``I``/``ı`` as ``i`` (no stray combining dot)."""
    text = unicodedata.normalize("NFC", str(raw))
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


def _sign_marks(text: str) -> tuple[bool, bool]:
    """Plus and minus signs in a header: ``(plus, minus)`` (decisions 25 and 31).

    ``text`` is already lower case. ``±`` is always both. A plus-like or a
    dash-like character is not a sign when the first non-space character on each
    side is a letter, a digit or ``^`` (a hyphen inside a word, ``Üst-Tolerans``,
    or inside a unit, ``N-m``, ``N - m``, ``10^-3 mm``); everywhere else it is a
    sign (``+/-``, ``-Tol``, ``Tol -``, ``(+)``, ``(-ve)``, ``(- mm)``, ``(+, mm)``).
    Brackets make no difference. One pass each way, no copies.
    """
    def joins(char: str) -> bool:
        return char.isalnum() or char == "^"

    length = len(text)
    joins_after = [False] * (length + 1)  # the first non-space character from here on joins
    for index in range(length - 1, -1, -1):
        char = text[index]
        joins_after[index] = joins_after[index + 1] if char.isspace() else joins(char)
    plus = minus = "±" in text
    joins_before = False                  # the last non-space character so far joins
    for index, char in enumerate(text):
        if (char in _HEADER_PLUS or char in _HEADER_MINUS) and not (
            joins_before and joins_after[index + 1]
        ):
            if char in _HEADER_PLUS:
                plus = True
            else:
                minus = True
        if not char.isspace():
            joins_before = joins(char)
    return plus, minus


def _dash_before_unit(text: str) -> bool:
    """Whether a lone dash stands between the name and a unit at the end (decision 29).

    ``tolerance – (mm)``: the dash follows a letter or digit (or the dot of an
    abbreviation, ``tol. – (mm)``), only a bracket holding a unit comes after it,
    and nothing else in the header is a sign.
    """
    unit = _BRACKET_SUFFIX.search(text)
    if unit is None or not _WORD.search(unit.group()):
        return False
    head = text[: unit.start()].rstrip()
    if not head or head[-1] not in _HEADER_MINUS:
        return False
    name = head[:-1].rstrip().rstrip(".")  # "Tol. – (mm)": the dot of an abbreviation is not a sign
    if not name or not name[-1].isalnum():
        return False
    return not any(_sign_marks(name + " " + unit.group().strip()))


def _without_dash(label: str) -> str:
    """``Tolerance – (mm)`` as ``Tolerance (mm)`` (only called when ``_dash_before_unit``)."""
    unit = _BRACKET_SUFFIX.search(label)
    if unit is None:
        return label
    return label[: unit.start()].rstrip()[:-1].rstrip() + " " + unit.group().strip()


def _classify_header(raw: Any) -> HeaderMatch:
    """Which specification column a header is (``key``; None if not recognised), with flags.

    The steps, in this order:

    1. A header longer than ``MAX_HEADER_LENGTH`` is not mapped (``too_long``).
    2. Normalise: Turkish ``İ``/``I``/``ı`` to ``i``, lower case.
    3. A unit or note in brackets at the end is dropped for the name
       (``LSL (mm)``, ``n [pcs]``; decision 11). A name that is not a tolerance
       name keeps its key whatever signs it carries (``LSL (-)`` is ``lsl``).
    4. A tolerance name is the tolerance word with at most one side word
       before or after it, once every bracket and every non-letter is taken
       out (``Üst-Tolerans``, ``Tol Lower``, ``Tolerance Upper``, ``Tol (mm) +``).
       Only that exact shape counts, so ``Upper Tolerance Limit``,
       ``Tolerance Class`` and ``Tol Max`` stay unrecognised.
    5. A tolerance header with a word for a limit, a total band or one side only
       anywhere, brackets included (``Tol (min)``, ``Tolerance (Upper Limits)``,
       ``Tolerans (toplam)``, ``Tol (unilateral)``, ``Tolerans (tek taraflı)``; see
       ``_UNSURE_WORDS``), or two signed numbers in a bracket (``Tol (+0/-0.2)``),
       is not recognised: no guess. A ``min`` that is part of a unit (``1/min``,
       ``min-1``, ``N·min``) is not such a word.
    6. Side words (Upper/Lower, Plus/Minus, Üst/Alt, Artı/Eksi), in the name or
       in a bracket (``Tol (alt)``, ``Tolerance (Upper)``), decide the side:
       ``tol_plus`` or ``tol_minus``. Words for both sides inside brackets
       (``Tol (plus/minus)``, ``Tolerans (artı/eksi)``) are the ``±`` in words:
       ``tol``. Words for both sides in the name (``Upper/Lower Tol``) or a
       bracket against the name (``Üst Tolerans (alt)``) make the header
       unrecognised rather than guessed.
    7. A lone dash between the name and a unit at the end (``Tolerance – (mm)``)
       may be a minus or only a separator. With a side word it is not a sign
       (``Upper Tol – (mm)`` is ``tol_plus``, no conflict); without one the header
       is ``tol_minus`` with ``dash_before_unit`` set, so the caller can warn.
    8. Otherwise the signs decide (see ``_sign_marks``): plus and minus ``tol``,
       plus only ``tol_plus``, minus only ``tol_minus``, none ``tol``.
    9. A side word against the signs (``Üst Tol (-)``, ``Upper Tol (+/-)``): the
       word wins and ``conflict`` is set, so the caller warns.

    A header that is only signs is the symmetric ``tol`` when it has both
    (``+/-``, ``±``) and unrecognised otherwise.
    """
    raw_text = str(raw)
    if len(raw_text.strip()) > MAX_HEADER_LENGTH:
        return HeaderMatch(None, too_long=True)
    text = _lower_header(raw_text)
    base = text
    while True:
        stripped = _BRACKET_SUFFIX.sub("", base)
        if stripped == base or not stripped.strip():
            break
        base = stripped
    key = _HEADER_MAP.get(_fold(base))
    if key == "subgroup_size" and _fold(base) == "n" and (
        _BRACKET_GROUP.sub("", text).strip() != "n"
        or any(_fold(word) in _SEQUENCE_WORDS for word in _WORD.findall(text))
    ):
        # The one-letter alias only as "n" itself, a bracket allowed ("n (adet)"): "N°",
        # "N.", "N#", "N (sıra)" number the rows (G2).
        return HeaderMatch(None)
    if key is not None and key not in _TOLERANCE_KEYS:
        return HeaderMatch(key)

    name, brackets = text, []
    while True:
        brackets += _BRACKET_GROUP.findall(name)
        unbracketed = _BRACKET_GROUP.sub(" ", name)
        if unbracketed == name:
            break
        name = unbracketed
    plus, minus = _sign_marks(text)

    match = _TOLERANCE_NAME.match(_fold(name))
    if match is None:
        if key is None and not _fold(name) and plus and minus:
            return HeaderMatch("tol")  # a header that is only a sign mark, like "+/-"
        return HeaderMatch(key)
    words = _WORD.findall(_MIN_IN_UNIT.sub(" ", text))
    if (
        any(_fold(word) in _UNSURE_WORDS for word in words)
        or _ONE_SIDED_TR.search(text)
        or any(_SIGNED_PAIR.search(content) for content in brackets)
    ):
        return HeaderMatch(None)  # a limit, a total band, one side only, perhaps: not guessed
    named = {_side_of_word(match.group(1)), _side_of_word(match.group(3))} - {None}
    bracketed = {
        _side_of_word(_fold(word)) for content in brackets for word in _WORD.findall(content)
    } - {None}
    if len(named) > 1 or (named and bracketed - named):
        return HeaderMatch(None)  # words for both sides around the name: not guessed
    dash_before_unit = _dash_before_unit(text)
    if dash_before_unit:
        plus = minus = False
    by_signs = "tol" if plus == minus else ("tol_plus" if plus else "tol_minus")
    if named:
        side = named.pop()
    elif len(bracketed) > 1:
        side = "tol"  # both side words in brackets, "(plus/minus)": the ± written in words
    elif bracketed:
        side = bracketed.pop()
    elif dash_before_unit:
        return HeaderMatch("tol_minus", dash_before_unit=True)
    else:
        return HeaderMatch(by_signs)
    return HeaderMatch(side, conflict=(plus or minus) and by_signs != side)


#: Words in a header bracket that are not a unit: side words, fillers (``(+ only)``,
#: ``(+ve)``), the names of the column itself (``Tolerans (Tolerance)``, ``Nominal (Hedef)``)
#: and "symmetric". Any other word in a bracket is taken as a unit.
_NOT_UNIT_WORDS = frozenset(_fold(w) for w in _UPPER_WORDS + _LOWER_WORDS + _TOLERANCE_WORDS + (
    "only", "ve", "sadece", "yalnız", "nominal", "hedef", "target", "symmetric", "symmetrical",
    "simetrik", "bilateral",
))
_UNIT_EDGE = "".join(_HEADER_PLUS | _HEADER_MINUS) + "±/,;: \t"
#: Units that make a tolerance relative to the nominal, not a deviation in the
#: characteristic's unit (G1): never converted, never read as a deviation.
_RELATIVE_UNITS = frozenset(("%", "‰", "ppm", "pct", "percent", "yüzde"))


def _header_unit(raw: Any) -> Optional[str]:
    """The unit a specification header gives in a bracket (``Tolerans (µm)`` -> ``µm``), or None.

    Signs, side words and fillers in a bracket are not a unit (``Tol (+/-)``,
    ``Tolerance (Upper)``, ``Tol (+ only)``); a bracket left without a letter
    or a ``%``-like sign (``Tol (+0.1)``) holds no unit. With several, the last.
    """
    text = unicodedata.normalize("NFC", str(raw))
    if len(text.strip()) > MAX_HEADER_LENGTH:
        return None
    found: Optional[str] = None
    for content in _BRACKET_GROUP.findall(text):
        kept = _WORD.sub(lambda m: "" if _fold(m.group()) in _NOT_UNIT_WORDS else m.group(), content)
        kept = " ".join(kept.strip(_UNIT_EDGE).split())
        if any(ch.isalpha() or ch in "%‰°" for ch in kept):
            found = kept
    return found


def _is_relative_unit(unit: str) -> bool:
    return _unit_key(unit).casefold() in _RELATIVE_UNITS


def _map_header(raw: Any) -> Optional[str]:
    """Which specification column a header is, or None (see ``_classify_header``)."""
    return _classify_header(raw).key


def _number(value: Any, decimal_comma: bool = True) -> tuple[Optional[float], Optional[str]]:
    """A limit cell as a number: ``(value, None)``, ``(None, None)`` when blank, ``(None, text)`` if bad.

    Text with a decimal comma is a number only when ``decimal_comma``; in a
    comma-separated file ``"1,000"`` may be a thousand.
    """
    if _is_blank(value):
        return None, None
    if isinstance(value, bool):
        return None, str(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        return (number, None) if math.isfinite(number) else (None, str(value))
    text = str(value).strip()
    number = _parse_comma(text) if decimal_comma else None
    if number is None:
        number = _parse_plain(text)
    if number is not None and math.isfinite(number):
        return number, None
    return None, text


def _whole_number(value: Any, decimal_comma: bool = True) -> tuple[Optional[int], Optional[str]]:
    number, bad = _number(value, decimal_comma)
    if bad is not None:
        return None, bad
    if number is None:
        return None, None
    if number != int(number) or number < 1:
        return None, _name_text(value) or str(value)
    return int(number), None


def _shown(value: Optional[float]) -> str:
    return "none" if value is None else f"{value:g}"


def _comma_in_spec_message(key: str, text: str) -> str:
    return (
        f"{key} '{text}' was not read: it contains a comma, and in a comma-separated file it "
        "cannot be told whether that is a decimal mark or a thousands separator. Write the "
        "number with a decimal point, or use ';' as the separator."
    )


#: An exponent written after a letter (``mm2``, ``min-1``, ``m^-1``) and a leading ``1/``
#: (``1/min``): digits that are part of a unit, not a scale factor.
_UNIT_EXPONENT_DIGITS = re.compile(r"(?<=[^\W\d_])\^?[-−⁻]?\d+|^\s*1\s*/")


def _is_scaled_unit(unit: str) -> bool:
    """Whether a unit carries a scale factor (``0.001 mm``, ``10^-3 mm``, ``x10-3``, ``1e-3 mm``)."""
    return any(ch in "0123456789" for ch in _UNIT_EXPONENT_DIGITS.sub("", unit))


def _row_ranges(numbers_: list[int]) -> str:
    """``[2, 3, 4, 7]`` as ``2-4, 7``; at most ten ranges, then ``…``."""
    ranges: list[str] = []
    start = previous = numbers_[0]
    for number in numbers_[1:] + [None]:
        if number is not None and number == previous + 1:
            previous = number
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        if number is not None:
            start = previous = number
    return ", ".join(ranges[:10]) + (", …" if len(ranges) > 10 else "")


class _UnitNotes:
    """The F2a and F2 unit notes of a table, one per column (decision K1), not one per row."""

    def __init__(self) -> None:
        self._rows: dict[tuple, list[int]] = {}
        self._example: dict[tuple, tuple[float, float]] = {}

    def taken(self, source: str, unit: str, label: str, number: int) -> None:
        self._rows.setdefault(("taken", source, unit, label), []).append(number)

    def converted(self, key: str, header_unit: str, unit: str, label: str, number: int,
                  value: float, converted: float) -> None:
        entry = ("converted", key, header_unit, unit, label)
        self._rows.setdefault(entry, []).append(number)
        self._example.setdefault(entry, (value, converted))

    def messages(self) -> list[str]:
        out = []
        for entry, rows in self._rows.items():
            where = f"Row {rows[0]}" if len(rows) == 1 else f"Rows {_row_ranges(rows)}"
            count = f"{len(rows)} row{'s' if len(rows) != 1 else ''}"
            if entry[0] == "taken":
                _, source, unit, label = entry
                out.append(
                    f"{where}: unit taken from the {source} header: '{unit}' (column '{label}') "
                    f"for {count}, as the characteristic has no unit of its own."
                )
            else:
                _, key, header_unit, unit, label = entry
                value, converted = self._example[entry]
                out.append(
                    f"{where}: {key} in {header_unit} (column '{label}') was converted to {unit}, "
                    f"the unit of the characteristic, for {count}; for example {value:g} "
                    f"{header_unit} is {converted:g} {unit}."
                )
        return out


def _unit_from_headers(
    values: dict[str, Optional[float]],
    header_units: dict[str, tuple[str, str]],
    number: int,
    notes: _UnitNotes,
) -> Optional[str]:
    """The unit of a characteristic that has none, from its headers (decision F2a), or None.

    The nominal's header first (``Nominal (mm)``); a tolerance in another metric
    length unit is then converted to it. Without one, the first tolerance header
    with a unit (``Tolerance (mm)``, the most common table), except µm: a nominal
    cannot be assumed to be in micrometres (the review's I1 case), so a µm
    tolerance stays without a unit and the row is not analysed, and so does a
    scaled unit (``0.001 mm``, ``10^-3 mm``, ``x10-3``: µm in other words). A
    relative unit (``%``) is never the unit. Only columns filled on this row count; a unit
    taken from a header is reported.
    """
    nominal = header_units.get("nominal")
    if nominal is not None and values.get("nominal") is not None:
        notes.taken("nominal", nominal[0], nominal[1], number)
        return nominal[0]
    for key in _TOLERANCE_KEYS:
        if key not in header_units or values.get(key) is None:
            continue
        unit, label = header_units[key]
        if _is_relative_unit(unit) or _length_um(unit) == 1 or _is_scaled_unit(unit):
            return None
        notes.taken("tolerance", unit, label, number)
        return unit
    return None


def _convert_header_units(
    values: dict[str, Optional[float]],
    unit: Optional[str],
    header_units: dict[str, tuple[str, str]],
    number: int,
    problems: list[str],
    notes: _UnitNotes,
) -> tuple[dict[str, Optional[float]], Optional[str]]:
    """Nominal and tolerances of one row in the unit of the characteristic (decision F2).

    A header unit is never dropped silently. The same unit as the
    characteristic: unchanged. Both metric length units (µm, mm, cm, m): the
    value is converted, with a note giving both values. A relative unit (``%``,
    ``‰``, ``ppm``) on a tolerance, a characteristic without a unit, or units
    with no conversion between them: the value is not used and the row gets a
    problem, so the characteristic is not analysed. A characteristic without a
    unit of its own takes one from the headers (decision F2a, see
    ``_unit_from_headers``). Returns the values and the characteristic's unit.
    """
    if unit is None:
        unit = _unit_from_headers(values, header_units, number, notes)
    out = dict(values)
    for key in ("nominal",) + _TOLERANCE_KEYS:
        value = values.get(key)
        if value is None or key not in header_units:
            continue
        header_unit, label = header_units[key]
        if key != "nominal" and _is_relative_unit(header_unit):
            problems.append(
                f"Column '{label}' gives the tolerance in '{header_unit}', relative to the "
                "nominal, not as a deviation in the unit of the characteristic; the limits were "
                "not derived. Give the tolerance in the unit of the characteristic."
            )
        elif unit is None:
            problems.append(
                f"Column '{label}' gives the {key} in '{header_unit}', but the characteristic has "
                "no unit, so it cannot be told whether the value needs converting; the limits "
                "were not derived. Fill in the unit column."
            )
        elif _same_unit(header_unit, unit):
            continue
        else:
            size, target = _length_um(header_unit), _length_um(unit)
            if size is None or target is None:
                problems.append(
                    f"Column '{label}' gives the {key} in '{header_unit}' and the characteristic "
                    f"is in '{unit}'; there is no conversion between them, so the limits were "
                    "not derived."
                )
            else:
                converted = value * size / target
                notes.converted(key, header_unit, unit, label, number, value, converted)
                out[key] = converted
                continue
        out[key] = None
    return out, unit


#: How important a loader warning is (decision F3), most important first. The lists
#: shown to the user (console, PDF) are cut from the end, so what changes a number of
#: the study or the limits of a characteristic must come first: a value far outside
#: its limits (scale), then units, a unit row, numbers that may be read two ways and
#: rows whose limits could not be set (unit, formula); then the reading of the
#: headers; then other row errors; then the unit notes, one per column (where a unit
#: was taken from or converted to: information, decision K1); then remarks about
#: single rows and cells.
_RANK_SCALE = 0
_RANK_LIMITS = 1
_RANK_HEADER = 2
_RANK_ROW_ERROR = 3
_RANK_UNIT_INFO = 4
_RANK_ROW = 5


def _in_order(ranked: list[tuple[int, str]]) -> list[str]:
    """Warnings most important first; the order within a rank is kept (stable sort)."""
    return [text for _, text in sorted(ranked, key=lambda item: item[0])]


def _numbers_the_rows(frame: pd.DataFrame, position: int) -> bool:
    """Whether the filled cells of a column are 1, 2, 3, ... in row order, at least 3 of them (K3)."""
    decimal_comma = bool(frame.attrs.get("decimal_comma", True))
    filled = [v for v in frame.iloc[:, position].tolist() if not _is_blank(v)]
    if len(filled) < 3:
        return False
    values = [_whole_number(v, decimal_comma)[0] for v in filled]
    return values == list(range(1, len(filled) + 1))


def parse_specs(
    frame: pd.DataFrame,
    *,
    units: Optional[dict[str, str]] = None,
) -> tuple[tuple[CharacteristicSpec, ...], list[str], list[str]]:
    """Turn a specification table into specs, errors and warnings (see ``_parse_specs``).

    The warnings come most important first (``_in_order``).
    """
    specs, errors, warnings = _parse_specs(frame, units=units)
    return specs, [e for _, e in errors], _in_order(warnings)


def _parse_specs(
    frame: pd.DataFrame,
    *,
    units: Optional[dict[str, str]] = None,
) -> tuple[tuple[CharacteristicSpec, ...], list[tuple[int, str]], list[tuple[int, str]]]:
    """Turn a specification table into specs, errors and warnings, each with its rank.

    Headers are recognised by a mapping (English and Turkish names; case,
    punctuation, a unit in brackets at the end and the Turkish ``İ``/``ı`` do
    not matter), see ``_HEADER_ALIASES``. Numbers may be written with a decimal
    comma.

    With a nominal, tolerance columns give the limits the explicit ``lsl`` and
    ``usl`` leave blank: ``USL = nominal + tol_plus`` (a signed deviation, may be
    negative); ``LSL = nominal + tol_minus`` when ``tol_minus`` is 0 or negative
    (signed) and ``nominal - tol_minus`` when it is positive (a size); a
    symmetric ``tol`` gives ``nominal`` plus and minus ``|tol|``. A negative
    ``tol_plus`` or a ``tol_minus`` written with an explicit ``+`` is reported as
    a warning with the limits computed. Explicit limits win over a differing
    tolerance, with a warning. Derived limits with ``LSL >= USL`` are a row error.

    A row with a problem comes back as a spec with ``error`` set (and is listed
    in ``errors``); it does not stop the others. When the ``characteristic``
    column is missing, no specs come back and ``errors`` says which headers were
    found. Rows without a name are skipped. Row numbers are the physical rows of
    the file or sheet when the frame comes from this module (header row 1 when
    the frame was built by hand).

    ``units`` are the units a unit row of the data gave, by column name
    (decision F1): one fills a blank unit cell; when both are given and differ,
    the specification table wins with a warning.
    """
    errors: list[str] = []
    warnings: list[str] = []
    columns: dict[str, int] = {}
    dash_columns: dict[int, str] = {}
    header_units: dict[str, tuple[str, str]] = {}   # key -> (unit in its header, header)
    for position, raw in enumerate(frame.columns):
        match = _classify_header(raw)
        key = match.key
        label = _name_text(raw)
        if match.too_long:
            warnings.append(
                f"Column '{label[:40]}...' in the specification table is longer than "
                f"{MAX_HEADER_LENGTH} characters and was ignored."
            )
            continue
        if match.conflict:
            side = {"tol_plus": "upper side", "tol_minus": "lower side"}.get(key, "both sides")
            plus, minus = _sign_marks(_lower_header(raw))
            signs = "plus and minus" if plus and minus else ("plus" if plus else "minus")
            warnings.append(
                f"Column '{label}' in the specification table names the {side} but carries "
                f"a {signs} sign; the side word was followed and it was read as {key}."
            )
        if match.dash_before_unit:
            dash_columns[position] = label
        if key == "subgroup_size" and label.lower() == "n" and _numbers_the_rows(frame, position):
            warnings.append(
                f"Column '{label}' in the specification table looks like a row number (1, 2, 3, "
                "... down the rows), not a subgroup size, and was ignored."
            )
            continue
        if key is None:
            warnings.append(
                f"Column '{label}' in the specification table was not recognised and was ignored."
            )
        elif key in columns:
            warnings.append(
                f"Column '{label}' in the specification table repeats '{key}' and was ignored."
            )
        else:
            columns[key] = position
            if key in _TOLERANCE_KEYS or key == "nominal":
                header_unit = _header_unit(raw)
                if header_unit is not None:
                    header_units[key] = (header_unit, label)
    if columns.get("tol_minus") in dash_columns and "tol_plus" not in columns:
        label = dash_columns[columns["tol_minus"]]
        warnings.append(
            f"Column '{label}' in the specification table was read as the lower tolerance "
            "(tol_minus) because of the dash, and the table has no upper tolerance column; if "
            "the dash only separates the unit and the tolerance is symmetric, write "
            f"'{_without_dash(label)}'."
        )
    if "characteristic" not in columns:
        found = ", ".join(f"'{_name_text(c)}'" for c in frame.columns) or "(none)"
        errors.append(
            "The specification table has no 'characteristic' column (also accepted: "
            f"karakteristik, name, ad). Columns found: {found}."
        )
        return (), [(_RANK_ROW_ERROR, e) for e in errors], [(_RANK_HEADER, w) for w in warnings]

    ranked: list[tuple[int, str]] = [(_RANK_HEADER, w) for w in warnings]
    unit_notes = _UnitNotes()
    ranked_errors: list[tuple[int, str]] = []
    decimal_comma = bool(frame.attrs.get("decimal_comma", True))
    physical = frame.attrs.get("row_numbers")
    if not isinstance(physical, list) or len(physical) != len(frame):
        physical = None

    def cell(row: Any, key: str) -> Any:
        return row[columns[key]] if key in columns else None

    specs: list[CharacteristicSpec] = []
    for index, row in enumerate(frame.itertuples(index=False, name=None)):
        number = physical[index] if physical else index + 2
        name = _name_text(cell(row, "characteristic"))
        if not name:
            if any(not _is_blank(v) for v in row):
                ranked.append((_RANK_ROW, f"Row {number}: has no characteristic name and was skipped."))
            continue
        problems: list[str] = []
        row_warnings: list[str] = []
        limit_notes: list[str] = []    # about the unit or the limits of the characteristic (F3)

        unit_cell = cell(row, "unit")
        unit = None if _is_blank(unit_cell) else _name_text(unit_cell) or None
        row_unit = (units or {}).get(_name_key(name))
        if unit is None:
            unit = row_unit
        elif row_unit is not None and not _same_unit(unit, row_unit):
            limit_notes.append(
                f"Row {number}: the unit '{unit}' of '{name}' differs from '{row_unit}' in the "
                "unit row of the data; the unit of the specification table was used."
            )

        def limit(key: str) -> Optional[float]:
            nonlocal limit_problem
            if isinstance(cell(row, key), _UnsavedFormula):
                problems.append(
                    f"The {key} cell holds a formula whose result is not saved in the file, so "
                    "the limit is unknown; open the file in Excel, save it and load it again."
                )
                limit_problem = True
                return None
            value, bad = _number(cell(row, key), decimal_comma)
            if bad is not None:
                if not decimal_comma and _DECIMAL_COMMA.match(bad):
                    problems.append(_comma_in_spec_message(key, bad))
                else:
                    problems.append(f"{key} '{bad}' is not a number.")
            return value

        limit_problem = False
        lsl, usl, nominal = limit("lsl"), limit("usl"), limit("nominal")
        tol, tol_plus, tol_minus = limit("tol"), limit("tol_plus"), limit("tol_minus")
        if header_units:
            before = len(problems)
            converted, unit = _convert_header_units(
                {"nominal": nominal, "tol": tol, "tol_plus": tol_plus, "tol_minus": tol_minus},
                unit, header_units, number, problems, unit_notes,
            )
            limit_problem = limit_problem or len(problems) > before
            nominal, tol = converted["nominal"], converted["tol"]
            tol_plus, tol_minus = converted["tol_plus"], converted["tol_minus"]

        derived_usl = derived_lsl = None
        if nominal is not None:
            if tol_plus is not None:
                derived_usl = nominal + tol_plus
            elif tol is not None:
                derived_usl = nominal + abs(tol)
            if tol_minus is not None:
                derived_lsl = nominal + tol_minus if tol_minus <= 0 else nominal - tol_minus
            elif tol is not None:
                derived_lsl = nominal - abs(tol)
        for label, explicit, derived in (("usl", usl, derived_usl), ("lsl", lsl, derived_lsl)):
            if explicit is not None and derived is not None and not math.isclose(
                explicit, derived, rel_tol=1e-9, abs_tol=1e-12
            ):
                row_warnings.append(
                    f"Row {number}: {label} {_shown(explicit)} differs from nominal and tolerance "
                    f"({_shown(derived)}); the explicit {label} was used."
                )
        used_derived = (usl is None and derived_usl is not None) or (
            lsl is None and derived_lsl is not None
        )
        if used_derived and tol is not None and (tol_plus is not None or tol_minus is not None):
            sources = []
            for label, explicit, sided in (("USL", usl, "tol_plus"), ("LSL", lsl, "tol_minus")):
                own = tol_plus if sided == "tol_plus" else tol_minus
                source = label.lower() if explicit is not None else (sided if own is not None else "tol")
                sources.append(f"{label} from {source}")
            row_warnings.append(
                f"Row {number}: both the symmetric tol and a one-sided tolerance are filled; "
                f"{', '.join(sources)}."
            )
        lsl_from_tolerance = lsl is None and derived_lsl is not None
        if usl is None:
            usl = derived_usl
        if lsl is None:
            lsl = derived_lsl

        minus_cell = cell(row, "tol_minus")
        explicit_plus_sign = isinstance(minus_cell, str) and minus_cell.strip()[:1] in _HEADER_PLUS
        if lsl_from_tolerance and tol_minus is not None and tol_minus > 0 and explicit_plus_sign:
            # A hole fit (+0.05/+0.02) puts the LSL above the nominal, but a positive lower
            # tolerance is a size subtracted from it (decision 4): the text cannot tell (G3).
            problems.append(
                f"tol_minus '{_name_text(minus_cell)}' carries an explicit plus sign, so it cannot "
                "be told whether the LSL is the nominal plus that value (a fit above the nominal) "
                "or minus it; the limits were not derived. Give the LSL explicitly, or write the "
                "lower tolerance without the plus sign when it is a size below the nominal."
            )
            limit_problem = True
            lsl = usl = None
        elif used_derived and tol_plus is not None and tol_plus < 0:
            row_warnings.append(
                f"Row {number}: tolerances were read as deviations from the nominal "
                f"(tol_plus is added to it; tol_minus is added when it is zero or negative, "
                f"subtracted when positive); LSL {_shown(lsl)}, USL {_shown(usl)}."
            )
        if used_derived and any(v is not None and not math.isfinite(v) for v in (lsl, usl)):
            problems.append(
                "the limits from nominal and tolerance are not finite numbers (the values are "
                "too large); the limits were not derived."
            )
            limit_problem = True
            lsl = usl = None
        if used_derived and lsl is not None and usl is not None and lsl >= usl:
            problems.append(
                f"the limits from nominal and tolerance are not valid: LSL {_shown(lsl)} is not "
                f"below USL {_shown(usl)}."
            )
        if (
            used_derived
            and nominal is not None
            and ((lsl is not None and nominal < lsl) or (usl is not None and nominal > usl))
        ):
            # A fit (shaft, hole): the nominal size lies outside the tolerance zone, so it
            # cannot serve as a target inside the limits.
            row_warnings.append(
                f"Row {number}: nominal {_shown(nominal)} is outside the limits from its "
                f"tolerances (LSL {_shown(lsl)}, USL {_shown(usl)}); it was not used as a target."
            )
            nominal = None

        size_value, bad = _whole_number(cell(row, "subgroup_size"), decimal_comma)
        if bad is not None:
            if not decimal_comma and _DECIMAL_COMMA.match(bad):
                problems.append(_comma_in_spec_message("subgroup_size", bad))
            else:
                problems.append(f"subgroup_size '{bad}' must be a whole number of at least 1.")

        chart: Optional[ChartKind] = None
        chart_cell = cell(row, "chart")
        if not _is_blank(chart_cell):
            key = _fold(chart_cell)
            if key and key != "auto":
                chart = _CHART_ALIASES.get(key)
                if chart is None:
                    problems.append(
                        f"chart '{_name_text(chart_cell)}' is not recognised; use xbar_r, xbar_s, "
                        "imr, or leave it empty or 'auto'."
                    )

        if not problems and (lsl is not None or usl is not None):
            # What the validation layer only warns about (a nominal on a limit); run_study
            # does not carry these, the capability page only shows them on screen (G6b).
            try:
                _, _, spec_warnings = make_spec(usl=usl, lsl=lsl, nominal=nominal, unit=unit)
            except (TypeError, ValueError, OverflowError):
                spec_warnings = []
            row_warnings += [f"Row {number}: {w}" for w in spec_warnings]
        message = f"Row {number}: " + " ".join(problems) if problems else None
        if message:
            errors.append(message)
            ranked_errors.append((_RANK_LIMITS if limit_problem else _RANK_ROW_ERROR, message))
        ranked += [(_RANK_LIMITS, w) for w in limit_notes] + [(_RANK_ROW, w) for w in row_warnings]
        specs.append(
            CharacteristicSpec(
                name=name,
                lsl=lsl,
                usl=usl,
                nominal=nominal,
                unit=unit,
                subgroup_size=size_value,
                chart=chart,
                error=message,
            )
        )
    ranked += [(_RANK_UNIT_INFO, w) for w in unit_notes.messages()]
    return tuple(specs), ranked_errors, ranked


# ---------------------------------------------------------------------------
# Public: the whole study
# ---------------------------------------------------------------------------
def load_study(
    data: bytes,
    filename: str,
    *,
    sheet: Optional[str] = None,
    specs_data: Optional[bytes] = None,
    specs_filename: str = "",
    specs_sheet: str = "Specs",
) -> StudyInput:
    """Read the measurements and the specification table of a study.

    Excel data: the specifications come from the sheet called ``specs_sheet``
    of the same workbook (any letter case) unless ``specs_data`` is given; the
    data sheet is ``sheet`` or the first sheet that is not the specification
    sheet. CSV/TXT data needs ``specs_data`` (a CSV or Excel file; in an Excel
    file the ``specs_sheet`` sheet, else the first one).

    Never raises: when the study cannot be read, ``ok`` is False and ``error``
    explains why. Problems with single characteristics stay in ``specs`` and
    ``warnings``, together with the warnings about numbers that could be read
    in two ways.
    """
    try:
        return _load_study(data, filename, sheet, specs_data, specs_filename, specs_sheet)
    except ValueError as exc:
        return StudyInput(ok=False, error=str(exc), source_name=filename)
    except Exception as exc:  # noqa: BLE001 - last guard: untrusted input must not crash the caller
        return StudyInput(
            ok=False, error=f"Could not read '{filename}': {exc}", source_name=filename
        )


def _load_study(
    data: bytes,
    filename: str,
    sheet: Optional[str],
    specs_data: Optional[bytes],
    specs_filename: str,
    specs_sheet: str,
) -> StudyInput:
    label = f"'{filename}'"
    extension = _extension(filename)
    spec_grid: Optional[_Grid] = None
    spec_label = ""
    spec_source: Optional[tuple[bytes, str]] = None   # an Excel specification sheet

    if extension in _EXCEL_EXTENSIONS:
        _check_size(data, label)
        book = _open_workbook(data, label)
        try:
            names = [str(n) for n in book.sheetnames]
            spec_name = _find_sheet(names, specs_sheet)
            if sheet is not None:
                data_sheet = _find_sheet(names, sheet)
                if data_sheet is None:
                    raise ValueError(
                        f"Sheet '{sheet}' was not found in {label}. "
                        f"Available sheets: {_sheet_list(names)}."
                    )
            else:
                skip = _sheet_key(specs_sheet)
                data_sheet = next((n for n in names if _sheet_key(n) != skip), None)
                if data_sheet is None:
                    raise ValueError(
                        f"{label} has no data sheet: the only sheet is the specification sheet "
                        f"'{specs_sheet}'. Available sheets: {_sheet_list(names)}."
                    )
            data_label = f"sheet '{data_sheet}' of {label}"
            grid = _excel_grid(book, data_sheet, data_label)
            if specs_data is None:
                if spec_name is None:
                    raise ValueError(
                        f"The specification sheet '{specs_sheet}' was not found in {label}. "
                        f"Available sheets: {_sheet_list(names)}. Add a sheet called "
                        f"'{specs_sheet}' or give the specification table as a separate file."
                    )
                spec_label = f"sheet '{spec_name}' of {label}"
                spec_grid = _excel_grid(book, spec_name, spec_label, typed=True)
                spec_source = (data, spec_name)
        finally:
            book.close()
    elif extension in _TEXT_EXTENSIONS or extension == ".xls":
        data_label = label
        grid = _read_grid(data, filename, label, sheet=None)
        if specs_data is None:
            raise ValueError(
                f"{label} is a text file, so the specification table must come as a separate "
                "file (CSV or Excel)."
            )
    else:
        raise _unsupported(filename)

    frame, data_warnings = _frame_from_grid(grid, data_label, convert=True, infer_numbers=True)
    frame, row_units, unit_row_warnings = _take_unit_row(frame, data_label)
    data_warnings += unit_row_warnings

    if spec_grid is None:
        spec_label = f"'{specs_filename or 'the specification file'}'"
        spec_ext = _extension(specs_filename)
        if not spec_ext:  # no usable name: tell a workbook from text by its first bytes
            spec_ext = ".xlsx" if bytes(specs_data[:4]) == b"PK\x03\x04" else ".csv"
        spec_file = specs_filename if _extension(specs_filename) else f"specs{spec_ext}"
        if spec_ext in _EXCEL_EXTENSIONS:
            _check_size(specs_data, spec_label)
            spec_book = _open_workbook(specs_data, spec_label)
            try:
                spec_names = [str(n) for n in spec_book.sheetnames]
                chosen = _find_sheet(spec_names, specs_sheet) or (
                    spec_names[0] if spec_names else None
                )
                if chosen is None:
                    raise ValueError(f"{spec_label} has no sheets.")
                spec_label = f"sheet '{chosen}' of {spec_label}"
                spec_grid = _excel_grid(spec_book, chosen, spec_label, typed=True)
            finally:
                spec_book.close()
            spec_source = (specs_data, chosen)
        else:
            spec_grid = _read_grid(specs_data, spec_file, spec_label, sheet=None)

    if spec_source is not None:
        _mark_unsaved_formulas(spec_grid, spec_source[0], spec_source[1], spec_label)
    try:
        spec_frame, spec_notes = _frame_from_grid(
            spec_grid, spec_label, convert=False, infer_numbers=False
        )
    except ValueError as exc:
        raise ValueError(f"The specification table is unusable: {exc}") from None

    specs, errors, warnings = _parse_specs(spec_frame, units=row_units)
    if not specs:
        raise ValueError(
            "; ".join(e for _, e in errors)
            if errors
            else f"The specification table ({spec_label}) has no characteristic rows."
        )
    return StudyInput(
        ok=True,
        frame=frame,
        specs=specs,
        warnings=tuple(_in_order(
            [(_RANK_SCALE, w) for w in _scale_warnings(frame, specs)]
            + [(_RANK_LIMITS, w) for w in data_warnings + spec_notes]
            + warnings
            + errors
        )),
        source_name=filename,
    )


#: How many times farther than a limit the median of a column may lie before the
#: loader suspects a thousands separator or a unit mix-up.
_SCALE_FACTOR = 100


def _column_median(frame: pd.DataFrame, position: int) -> Optional[float]:
    values = [
        float(v)
        for v in frame.iloc[:, position].tolist()
        if isinstance(v, numbers.Real) and not isinstance(v, bool) and math.isfinite(float(v))
    ]
    if not values:
        return None
    values.sort()
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def _far_apart(a: float, b: float) -> bool:
    """Whether two non-zero numbers differ in magnitude by more than the scale factor."""
    big, small = max(abs(a), abs(b)), min(abs(a), abs(b))
    return big / small > _SCALE_FACTOR


def _beyond(median: float, limit: Optional[float], *, upper: bool) -> bool:
    """Whether the median breaks the limit by far more than the scale factor.

    Only when median and limit have the same sign: a median of the other sign
    is simply outside the limit (a negative clearance against a positive LSL),
    not a different scale.
    """
    if limit is None or limit == 0 or median == 0 or (median > 0) != (limit > 0):
        return False
    broken = median > limit if upper else median < limit
    return broken and _far_apart(median, limit)


def _scale_warnings(frame: pd.DataFrame, specs: tuple[CharacteristicSpec, ...]) -> list[str]:
    """Warn when a column's median lies absurdly far outside its characteristic's limits.

    Only for a characteristic with a valid specification row and exactly one
    data column of that name; anything else stays silent. The median being 100
    times beyond a limit, on the side where it breaks that limit (above the
    USL, below the LSL), usually means a thousands separator was read as a
    decimal mark, or the unit differs. Data far inside a one-sided limit (a
    flatness far below its USL) is normal and not flagged. Values are never
    changed.
    """
    positions: dict[str, list[int]] = {}
    for position, column in enumerate(frame.columns):
        positions.setdefault(_name_key(column), []).append(position)
    out: list[str] = []
    seen: set[str] = set()
    for spec in specs:
        name = str(spec.name).strip()
        key = _name_key(name)
        first = key not in seen
        seen.add(key)
        if not first or spec.error or len(positions.get(key, [])) != 1:
            continue
        median = _column_median(frame, positions[key][0])
        if median is None or median == 0:
            continue
        lsl, usl = spec.lsl, spec.usl
        above = _beyond(median, usl, upper=True)
        below = _beyond(median, lsl, upper=False)
        if above or below:
            out.append(
                f"Column '{name}': the median of the measurements ({median:g}) is more than "
                f"{_SCALE_FACTOR} times beyond the specification limits (LSL {_shown(lsl)}, "
                f"USL {_shown(usl)}). A thousands separator read as a decimal mark, or a "
                "different unit, may be the cause; the values were not changed."
            )
    return out
