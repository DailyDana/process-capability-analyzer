"""Load a capability study from a customer's files.

A study is a wide measurement table (one column per characteristic) plus a
specification table (one row per characteristic). Both come from files the
customer sent, so everything here treats the input as untrusted and untidy:
decimal commas, semicolon separators, blank rows, broken cells, missing
columns. The loader never raises for such input; it returns a
:class:`StudyInput` whose ``error`` says what is wrong in plain language.

Nothing in a file is ever evaluated. Cells are read as values (an Excel
formula is read as the value Excel last stored for it), the file name is only
ever echoed as text, and a file is never opened as a path.

The result feeds :func:`app.services.study.run_study`.

Where a problem concerns one characteristic only (a bad limit, an unknown
chart name), the row becomes a :class:`CharacteristicSpec` with ``error`` set,
so ``run_study`` reports that characteristic as failed and the others go on.
Duplicate names, unknown data columns and the like are left to ``run_study``.
"""

from __future__ import annotations

import csv
import io
import math
import numbers
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd

from app.services.analysis import ChartKind
from app.services.study import CharacteristicSpec

__all__ = ["StudyInput", "read_table", "parse_specs", "load_study"]

#: Largest accepted upload, and largest accepted size of an Excel file once unzipped.
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UNZIPPED_BYTES = 400 * 1024 * 1024
#: Largest accepted table, in cells.
MAX_CELLS = 10_000_000

_EXCEL_EXTENSIONS = (".xlsx", ".xlsm")
_TEXT_EXTENSIONS = (".csv", ".txt", ".tsv")

#: A number written with a decimal comma ("12,5"); thousands separators do not match.
_DECIMAL_COMMA = re.compile(r"^\s*-?\d+,\d+\s*$")
#: A plain number as text (decimal point); stricter than ``float`` (no "nan", "inf", "1_0").
_PLAIN_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_QUOTED = re.compile(r'"[^"]*"')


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


def _extension(filename: str) -> str:
    name = (filename or "").strip().lower()
    for ext in _EXCEL_EXTENSIONS + _TEXT_EXTENSIONS + (".xls",):
        if name.endswith(ext):
            return ext
    return ""


def _find_sheet(names: list[str], wanted: str) -> Optional[str]:
    """A sheet by name, exact first, then ignoring case and surrounding blanks."""
    if wanted in names:
        return wanted
    key = str(wanted).strip().casefold()
    for name in names:
        if str(name).strip().casefold() == key:
            return name
    return None


def _sheet_list(names: list[str]) -> str:
    return ", ".join(f"'{n}'" for n in names) if names else "(none)"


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
            f"{label} is too large ({len(raw) // (1024 * 1024)} MB); "
            f"the limit is {MAX_FILE_BYTES // (1024 * 1024)} MB."
        )


def _open_workbook(raw: bytes, label: str) -> pd.ExcelFile:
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
        return pd.ExcelFile(io.BytesIO(raw), engine="openpyxl")
    except Exception as exc:  # noqa: BLE001 - surfaced as a plain message
        raise ValueError(f"Could not read {label}: {exc}") from None


def _excel_grid(book: pd.ExcelFile, sheet: str, label: str) -> list[list[Any]]:
    try:
        raw = book.parse(sheet_name=sheet, header=None, dtype=object)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Could not read {label}: {exc}") from None
    if raw.size > MAX_CELLS:
        raise ValueError(f"{label} is too large ({raw.size} cells); the limit is {MAX_CELLS}.")
    return [[None if _is_blank(v) else v for v in row] for row in raw.itertuples(index=False)]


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
    When no candidate fits all lines, the first one found in the header line is
    taken (a ragged table); a header without any separator means one column.
    """
    if extension == ".tsv":
        return "\t"
    sample = [line for line in text.splitlines() if line.strip(" ")][:10]
    if not sample:
        return None
    unquoted = [_QUOTED.sub("", line) for line in sample]
    for candidate in ("\t", ";", ","):
        counts = {line.count(candidate) for line in unquoted}
        if len(counts) == 1 and counts.pop() >= 1:
            return candidate
    # Ragged rows (too long or too short) break the equal-count test. If the
    # header itself has a separator the file is a table, not a single column,
    # and the rows are then checked against the header's width.
    for candidate in ("\t", ";", ","):
        if unquoted[0].count(candidate) >= 1:
            return candidate
    return None


def _text_grid(raw: bytes, extension: str, label: str) -> list[list[Any]]:
    text = _decode(raw, label)
    delimiter = _choose_delimiter(text, extension)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter or "\x1f")
    grid: list[list[Any]] = []
    width: Optional[int] = None
    try:
        for row in reader:
            if not row:  # a truly empty line
                continue
            cells = [c.strip() or None for c in row]
            if width is None:
                width = len(cells)
            elif len(cells) > width:
                extra = cells[width:]
                if any(c is not None for c in extra):
                    raise ValueError(
                        f"Line {reader.line_num} of {label} has {len(cells)} values but the "
                        f"header has {width}. Check for a separator inside a value that is not "
                        f"in quotes."
                    )
                cells = cells[:width]
            grid.append(cells)
            if len(grid) * (width or 1) > MAX_CELLS:
                raise ValueError(f"{label} is too large; the limit is {MAX_CELLS} cells.")
    except csv.Error as exc:
        raise ValueError(f"Could not read {label}: {exc}") from None
    return grid


def _convert_cell(value: Any, *, infer_numbers: bool) -> Any:
    """Data cell: blank -> None, text numbers (decimal comma, or any when inferring) -> float."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return None
    if _DECIMAL_COMMA.match(text):
        return float(text.replace(",", "."))
    if infer_numbers and _PLAIN_NUMBER.match(text):
        return float(text)
    return text


def _frame_from_grid(
    grid: list[list[Any]], label: str, *, convert: bool, infer_numbers: bool
) -> pd.DataFrame:
    """Table from a grid whose first non-blank row is the header.

    Leading and trailing blank rows are dropped, blank rows in between stay (a
    blank row is a missing measurement for every characteristic). Columns with
    neither a header nor any value are dropped. With ``convert`` the data cells
    are converted by :func:`_convert_cell`; header text is never converted.
    """
    start = 0
    while start < len(grid) and all(_is_blank(c) for c in grid[start]):
        start += 1
    end = len(grid)
    while end > start and all(_is_blank(c) for c in grid[end - 1]):
        end -= 1
    rows = grid[start:end]
    if not rows:
        raise ValueError(f"{label} contains no columns.")
    width = max(len(r) for r in rows)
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
    data = {
        position: [
            _convert_cell(r[j], infer_numbers=infer_numbers) if convert else r[j] for r in body
        ]
        for position, j in enumerate(keep)
    }
    frame = pd.DataFrame(data, dtype=object)
    frame.columns = names  # duplicates are kept on purpose; run_study reports them
    if convert:  # all-number columns become float64; anything else stays as read
        for column in range(frame.shape[1]):
            cells = frame.iloc[:, column].tolist()
            if all(
                v is None or (isinstance(v, numbers.Real) and not isinstance(v, bool))
                for v in cells
            ):
                frame.isetitem(column, pd.Series(cells, dtype="float64", index=frame.index))
    return frame


def _read_grid(
    raw: bytes,
    filename: str,
    label: str,
    *,
    sheet: Optional[str],
    book: Optional[pd.ExcelFile] = None,
) -> list[list[Any]]:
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
        if book is None:
            _check_size(raw, label)
            book = _open_workbook(raw, label)
        names = [str(n) for n in book.sheet_names]
        chosen = names[0] if sheet is None and names else _find_sheet(names, sheet or "")
        if chosen is None:
            raise ValueError(
                f"Sheet '{sheet}' was not found in {label}. Available sheets: {_sheet_list(names)}."
            )
        return _excel_grid(book, chosen, f"sheet '{chosen}' of {label}")
    raise ValueError(
        f"Unsupported file type '{filename}'. Please use a CSV (.csv/.txt/.tsv) "
        "or Excel (.xlsx/.xlsm) file."
    )


# ---------------------------------------------------------------------------
# Public: measurement table
# ---------------------------------------------------------------------------
def read_table(data: bytes, filename: str, *, sheet: Optional[str] = None) -> pd.DataFrame:
    """Read a CSV/TXT/TSV or Excel (.xlsx/.xlsm) file into a table of raw cells.

    Text files: the separator is found from the first lines (tab, ``;`` or
    ``,``; no separator at all means a single column), the encoding is UTF-8
    (with or without BOM), else Windows-1254. Column names are stripped.
    Numbers written as text with a decimal comma (``12,5``) become numbers in
    every cell. Excel: the first sheet unless ``sheet`` names another one
    (case-insensitive).

    Raises ``ValueError`` with a plain message for anything unreadable.
    """
    label = f"'{filename}'"
    grid = _read_grid(data, filename, label, sheet=sheet)
    return _frame_from_grid(grid, label, convert=True, infer_numbers=True)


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
    ),
    "tol_minus": ("alttolerans", "alttol", "eksitolerans", "tolminus"),
    "tol": ("tolerans", "tolerance", "tol"),
}
_HEADER_MAP = {_fold(alias): key for key, aliases in _HEADER_ALIASES.items() for alias in aliases}

_CHART_ALIASES = {
    "xbarr": ChartKind.XBAR_R,
    "xr": ChartKind.XBAR_R,
    "xbars": ChartKind.XBAR_S,
    "xs": ChartKind.XBAR_S,
    "imr": ChartKind.IMR,
}


def _map_header(raw: Any) -> Optional[str]:
    text = str(raw)
    if "±" in text:  # a sign in the header means "plus or minus"
        return "tol"
    key = _HEADER_MAP.get(_fold(text))
    if key == "tol":  # "Tol +" / "Tol -"
        if "+" in text:
            return "tol_plus"
        if "-" in text or "−" in text:
            return "tol_minus"
    return key


def _number(value: Any) -> tuple[Optional[float], Optional[str]]:
    """A limit cell as a number: ``(value, None)``, ``(None, None)`` when blank, ``(None, text)`` if bad."""
    if _is_blank(value):
        return None, None
    if isinstance(value, bool):
        return None, str(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        return (number, None) if math.isfinite(number) else (None, str(value))
    text = str(value).strip()
    candidate = text[1:] if text.startswith("+") else text
    if _DECIMAL_COMMA.match(candidate):
        candidate = candidate.replace(",", ".")
    if _PLAIN_NUMBER.match(candidate):
        number = float(candidate)
        if math.isfinite(number):
            return number, None
    return None, text


def _whole_number(value: Any) -> tuple[Optional[int], Optional[str]]:
    number, bad = _number(value)
    if bad is not None:
        return None, bad
    if number is None:
        return None, None
    if number != int(number) or number < 1:
        return None, _name_text(value) or str(value)
    return int(number), None


def parse_specs(
    frame: pd.DataFrame,
) -> tuple[tuple[CharacteristicSpec, ...], list[str], list[str]]:
    """Turn a specification table into specs, errors and warnings.

    Headers are recognised by a mapping (English and Turkish names; case,
    punctuation and the Turkish ``İ``/``ı`` do not matter), see
    ``_HEADER_ALIASES``. Besides the limits, a nominal with tolerance columns
    gives the limits: ``USL = nominal + |plus tolerance|`` and ``LSL = nominal -
    |minus tolerance|`` (a symmetric ``tol`` gives both); explicit ``lsl`` and
    ``usl`` win. Numbers may be written with a decimal comma.

    A row with a problem comes back as a spec with ``error`` set (and is listed
    in ``errors``); it does not stop the others. When the ``characteristic``
    column is missing, no specs come back and ``errors`` says which headers were
    found. Rows without a name are skipped. Row numbers count the header as row
    1.
    """
    errors: list[str] = []
    warnings: list[str] = []
    columns: dict[str, int] = {}
    for position, raw in enumerate(frame.columns):
        key = _map_header(raw)
        label = _name_text(raw)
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
    if "characteristic" not in columns:
        found = ", ".join(f"'{_name_text(c)}'" for c in frame.columns) or "(none)"
        errors.append(
            "The specification table has no 'characteristic' column (also accepted: "
            f"karakteristik, name, ad). Columns found: {found}."
        )
        return (), errors, warnings

    def cell(row: Any, key: str) -> Any:
        return row[columns[key]] if key in columns else None

    specs: list[CharacteristicSpec] = []
    for index, row in enumerate(frame.itertuples(index=False, name=None)):
        number = index + 2
        name = _name_text(cell(row, "characteristic"))
        if not name:
            if any(not _is_blank(v) for v in row):
                warnings.append(f"Row {number}: has no characteristic name and was skipped.")
            continue
        problems: list[str] = []

        def limit(key: str) -> Optional[float]:
            value, bad = _number(cell(row, key))
            if bad is not None:
                problems.append(f"{key} '{bad}' is not a number.")
            return value

        lsl, usl, nominal = limit("lsl"), limit("usl"), limit("nominal")
        tol, tol_plus, tol_minus = limit("tol"), limit("tol_plus"), limit("tol_minus")
        if nominal is not None:
            plus = tol_plus if tol_plus is not None else tol
            minus = tol_minus if tol_minus is not None else tol
            if usl is None and plus is not None:
                usl = nominal + abs(plus)
            if lsl is None and minus is not None:
                lsl = nominal - abs(minus)

        size_value, bad = _whole_number(cell(row, "subgroup_size"))
        if bad is not None:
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

        unit_cell = cell(row, "unit")
        unit = None if _is_blank(unit_cell) else _name_text(unit_cell) or None

        message = f"Row {number}: " + " ".join(problems) if problems else None
        if message:
            errors.append(message)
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
    return tuple(specs), errors, warnings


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
    ``warnings``.
    """
    try:
        return _load_study(
            data, filename, sheet, specs_data, specs_filename, specs_sheet
        )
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
    spec_grid: Optional[list[list[Any]]] = None
    spec_label = ""

    if extension in _EXCEL_EXTENSIONS:
        _check_size(data, label)
        book = _open_workbook(data, label)
        names = [str(n) for n in book.sheet_names]
        spec_name = _find_sheet(names, specs_sheet)
        if sheet is not None:
            data_sheet = _find_sheet(names, sheet)
            if data_sheet is None:
                raise ValueError(
                    f"Sheet '{sheet}' was not found in {label}. "
                    f"Available sheets: {_sheet_list(names)}."
                )
        else:
            skip = str(specs_sheet).strip().casefold()
            data_sheet = next((n for n in names if n.strip().casefold() != skip), None)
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
            spec_grid = _excel_grid(book, spec_name, spec_label)
    elif extension in _TEXT_EXTENSIONS or extension == ".xls":
        data_label = label
        grid = _read_grid(data, filename, label, sheet=None)
        if specs_data is None:
            raise ValueError(
                f"{label} is a text file, so the specification table must come as a separate "
                "file (CSV or Excel)."
            )
    else:
        raise ValueError(
            f"Unsupported file type '{filename}'. Please use a CSV (.csv/.txt/.tsv) "
            "or Excel (.xlsx/.xlsm) file."
        )

    frame = _frame_from_grid(grid, data_label, convert=True, infer_numbers=True)

    if spec_grid is None:
        spec_name_given = specs_filename or "the specification file"
        spec_label = f"'{spec_name_given}'"
        spec_ext = _extension(specs_filename)
        if not spec_ext:  # no usable name: tell a workbook from text by its first bytes
            spec_ext = ".xlsx" if bytes(specs_data[:4]) == b"PK\x03\x04" else ".csv"
        spec_file = specs_filename if _extension(specs_filename) else f"specs{spec_ext}"
        if spec_ext in _EXCEL_EXTENSIONS:
            _check_size(specs_data, spec_label)
            spec_book = _open_workbook(specs_data, spec_label)
            spec_names = [str(n) for n in spec_book.sheet_names]
            chosen = _find_sheet(spec_names, specs_sheet) or (spec_names[0] if spec_names else None)
            if chosen is None:
                raise ValueError(f"{spec_label} has no sheets.")
            spec_label = f"sheet '{chosen}' of {spec_label}"
            spec_grid = _excel_grid(spec_book, chosen, spec_label)
        else:
            spec_grid = _read_grid(specs_data, spec_file, spec_label, sheet=None)

    try:
        spec_frame = _frame_from_grid(spec_grid, spec_label, convert=False, infer_numbers=False)
    except ValueError as exc:
        raise ValueError(f"The specification table is unusable: {exc}") from None

    specs, errors, warnings = parse_specs(spec_frame)
    if not specs:
        raise ValueError(
            "; ".join(errors)
            if errors
            else f"The specification table ({spec_label}) has no characteristic rows."
        )
    return StudyInput(
        ok=True,
        frame=frame,
        specs=specs,
        warnings=tuple(warnings + errors),
        source_name=filename,
    )
