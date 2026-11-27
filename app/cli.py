"""Command line: ``spc-analyzer study DATA`` turns a customer's file into one PDF report.

The command reads the measurement file and its specification table
(:func:`app.services.study_loader.load_study`), runs the capability study
(:func:`app.services.study.run_study`) and writes the study report
(:func:`app.reporting.study_pdf.build_study_pdf_bytes`), optionally with a CSV
summary.

Exit codes:

* :data:`EXIT_OK` (0): the report was written and every characteristic was
  analysed. An unstable or not capable process is a result, not an error.
* :data:`EXIT_PARTIAL` (1): the report was written but at least one
  characteristic could not be analysed (also when none could; the report says
  why).
* :data:`EXIT_USAGE` (2): invalid arguments, a file or sheet that cannot be
  read, no specification table, an output that cannot be written, or an
  unexpected internal error. If the summary cannot be written after the
  report was, the message says where the report is.
* :data:`EXIT_INTERRUPTED` (130): stopped with Ctrl+C (one line, no traceback),
  also while the libraries are still loading.

``--lang`` (``en`` or ``tr``, checked by argparse) is the language of the
report, of the summary table and of the progress and result lines printed
here. Error messages, warnings and notes stay in English.

Nothing is half written: outputs go to a temporary file first and replace the
target only when complete.

Everything from the customer's files (file names, cell texts, loader
warnings) is untrusted. On the console it is shown on one line with control
characters and escape sequences made visible (:func:`console_text`); in the
CSV summary, text cells that a spreadsheet would read as a formula are
prefixed with ``'`` (:func:`csv_cell`). No argument or cell ever reaches a
shell, ``eval`` or a subprocess.

Output files: ``--out`` and ``--summary`` are written exactly where given; the
default report goes next to the data file, named after it
(:func:`default_report_path`). An existing output file is replaced, except
that the command refuses to write over its own input files or to write the
report and the summary to the same file.
"""

from __future__ import annotations

import sys

# Loading the libraries (pandas, matplotlib, ReportLab) takes a few seconds; Ctrl+C
# then is answered like Ctrl+C later: one line and exit code 130, no traceback.
try:
    import argparse
    import csv
    import io
    import numbers
    import os
    import re
    import tempfile
    import unicodedata
    import warnings
    from pathlib import Path
    from typing import Callable, Optional, Sequence, TextIO

    from app.i18n import DEFAULT_LANG, LANGS, t
    from app.reporting.pdf_report import clean_text, clip_text
    from app.reporting.study_pdf import (
        SUMMARY_KEYS,
        StudyMeta,
        build_study_pdf_bytes,
        listed_warnings,
        summary_rows,
        summary_table,
    )
    from app.services.study import StudyOptions, StudyStatus, run_study
    from app.services.study_loader import MAX_FILE_BYTES, load_study
    from app.spc.rules import RuleSet
except KeyboardInterrupt:
    try:
        sys.stderr.write("Interrupted.\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    raise SystemExit(130) from None  # EXIT_INTERRUPTED (defined below)

__all__ = [
    "EXIT_OK",
    "EXIT_PARTIAL",
    "EXIT_USAGE",
    "EXIT_INTERRUPTED",
    "MAX_CONSOLE_WARNINGS",
    "main",
    "console_text",
    "console_path",
    "csv_cell",
    "default_report_path",
]

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_USAGE = 2
#: Ctrl+C (128 + SIGINT, the shell convention).
EXIT_INTERRUPTED = 130

PROG = "spc-analyzer"
#: Loader warnings printed on the console; the report lists all of them.
MAX_CONSOLE_WARNINGS = 20
#: Longest untrusted text printed on one console line.
CONSOLE_TEXT_LIMIT = 1000
#: Widest console table column (characters); longer cells are cut with "…".
CONSOLE_COLUMN_LIMIT = 40
#: Longest file name stem used for the default report name.
STEM_LIMIT = 120
REPORT_SUFFIX = "_study.pdf"

_NUMERIC_COLUMNS = {0, 3, 6, 7, 8, 9}  # "#", "n", Cp, Cpk, Pp, Ppk: right-aligned
#: First characters that make a spreadsheet read a text cell as a formula.
_FORMULA_START = ("=", "+", "-", "@")
#: Characters not allowed in a Windows file name (and the path separators).
_UNSAFE_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{base}{suffix}" for base in ("COM", "LPT") for suffix in (*"0123456789", "¹", "²", "³")
}


class CliError(Exception):
    """A problem the user can fix; reported as one line on stderr with exit code 2."""


# ---------------------------------------------------------------------------
# Untrusted text on the console and in the CSV
# ---------------------------------------------------------------------------
def console_text(value: object, limit: int = CONSOLE_TEXT_LIMIT) -> str:
    """Untrusted text for one console line.

    Line breaks become `` ↵ ``, tabs `` ⇥ ``; control and format characters
    (ESC and so every ANSI escape sequence, C1 controls, bidirectional
    controls) become a visible ``[U+XXXX]``; lone surrogates become U+FFFD.
    The result is clipped to ``limit`` characters with a visible mark.
    """
    return clip_text(clean_text(value), limit)


def console_path(value: object, limit: int = CONSOLE_TEXT_LIMIT) -> str:
    """A file path (or a message built from paths) for one console line.

    Unlike :func:`console_text` this does not depend on the report font: only
    what can harm a terminal is changed. Control, format, line and paragraph
    separator characters (Unicode Cc, Cf, Zl, Zp: ESC, C1, CR, LF, U+2028,
    U+202E ...) become ``[U+XXXX]``, a lone surrogate becomes U+FFFD; CJK,
    emoji and every other character are kept, so the path shown is the path
    on disk. Clipped to ``limit`` characters with a visible mark.
    """
    text = "" if value is None else str(value)
    out = []
    for ch in text:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            out.append(chr(0xFFFD))
        elif unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp"):
            out.append(f"[U+{cp:04X}]")
        else:
            out.append(ch)
    return clip_text("".join(out), limit)


def csv_cell(value: object) -> str:
    """One CSV summary cell: raw, language-independent, safe to open in a spreadsheet.

    ``None`` is an empty cell, booleans ``true``/``false``, numbers in full
    precision with a decimal point (``repr`` of the float, ``inf``/``nan`` as
    such); numbers are never changed. Text cells are made safe for a
    spreadsheet whatever its list separator is (Turkish Excel splits a CSV
    line at ``;``, so the middle of one cell can become a cell of its own):

    * line breaks, tabs and other control characters become one blank (so a
      cell never splits a row), a lone surrogate U+FFFD;
    * a formula character (``=``, ``+``, ``-``, ``@`` or a full-width form
      such as ``＝``) gets a ``'`` in front of it when it starts the cell
      (after blanks, double quotes and invisible characters) or follows a
      list separator (``;``, ``,``, full-width ``；`` ``，``, Arabic ``؛``
      ``،``) and blanks, double quotes or invisible characters after it (a
      doubled quote reads as an empty quoted field in such a spreadsheet).
      At the start of the cell the ``'`` is put first.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real):
        return repr(float(value))
    return _neutralise(str(value))


def _is_control(ch: str) -> bool:
    return unicodedata.category(ch) in ("Cc", "Zl", "Zp")


#: List separators a spreadsheet may split a CSV line at.
_LIST_SEPARATORS = frozenset(";,；，؛،")


def _is_skippable(ch: str) -> bool:
    """Blank, double quote or invisible: does not end the run before a formula character."""
    return ch.isspace() or ch == '"' or unicodedata.category(ch) == "Cf"


def _is_formula_char(ch: str) -> bool:
    return unicodedata.normalize("NFKC", ch)[:1] in _FORMULA_START


def _neutralise(text: str) -> str:
    # Runs of control characters (CR, LF, tab, U+2028 ...) become one blank; a lone
    # surrogate, which UTF-8 cannot encode, becomes U+FFFD.
    flat: list[str] = []
    for ch in text:
        if 0xD800 <= ord(ch) <= 0xDFFF:
            flat.append("\ufffd")
        elif _is_control(ch):
            if not flat or flat[-1] != " ":
                flat.append(" ")
        else:
            flat.append(ch)
    out: list[str] = []
    at_start = True      # only blanks/quotes/invisible characters so far
    after_sep = False    # a list separator and then only blanks/quotes/invisible characters
    for ch in flat:
        if _is_formula_char(ch) and (at_start or after_sep):
            if at_start:
                out.insert(0, "'")
            else:
                out.append("'")
        out.append(ch)
        if ch in _LIST_SEPARATORS:
            after_sep, at_start = True, False
        elif not _is_skippable(ch):
            after_sep = at_start = False
    return "".join(out)


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
def default_report_path(data_path: Path) -> Path:
    """``<data stem>_study.pdf`` in the data file's folder.

    The stem is made safe for any file system: characters Windows does not
    allow (path separators, ``:``, control characters) become ``_``, leading
    and trailing dots and blanks are removed, a reserved device name (``CON``,
    ``NUL``, ``COM1`` ...) gets a ``_`` prefix and the stem is cut to
    :data:`STEM_LIMIT` characters. An empty result becomes ``study``.
    """
    resolved = data_path.resolve()
    stem = resolved.stem
    stem = _UNSAFE_NAME_CHARS.sub("_", stem)
    stem = "".join("_" if unicodedata.category(ch) in ("Cc", "Cf", "Cs") else ch for ch in stem)
    stem = stem.strip(" .")[:STEM_LIMIT].strip(" .")
    if not stem:
        stem = "study"
    if stem.split(".")[0].strip().upper() in _RESERVED_NAMES:
        stem = "_" + stem
    return resolved.parent / f"{stem}{REPORT_SUFFIX}"


def _same_file(a: Path, b: Path) -> bool:
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _check_output(path: Path, what: str, inputs: Sequence[Path]) -> Path:
    """The output path, checked before any work is done."""
    try:
        return _check_output_path(path, what, inputs)
    except (OSError, ValueError) as exc:   # a NUL byte, a name the system refuses
        raise CliError(f"The {what} path '{console_path(path)}' cannot be used: "
                       f"{console_text(getattr(exc, 'strerror', None) or exc)}.") from None


def _check_output_path(path: Path, what: str, inputs: Sequence[Path]) -> Path:
    if any(_same_file(path, source) for source in inputs):
        raise CliError(f"The {what} path '{console_path(path)}' is one of the input files; "
                       "refusing to write over it.")
    if path.is_dir():
        raise CliError(f"The {what} path '{console_path(path)}' is a folder, not a file.")
    parent = path.resolve().parent
    if not parent.is_dir():
        raise CliError(f"The folder for the {what} '{console_path(parent)}' does not exist.")
    return path


def _read_input(path: Path, what: str) -> bytes:
    """The bytes of an input file; never more than the loader accepts."""
    shown = console_path(path)
    try:
        if not path.exists():
            raise CliError(f"The {what} '{shown}' was not found.")
        if not path.is_file():
            raise CliError(f"The {what} '{shown}' is not a file.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise CliError(f"The {what} '{shown}' is larger than "
                           f"{MAX_FILE_BYTES // (1024 * 1024)} MB.")
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except (OSError, ValueError) as exc:
        raise CliError(f"The {what} '{shown}' could not be read: "
                       f"{console_text(getattr(exc, 'strerror', None) or exc)}.") from None
    if len(data) > MAX_FILE_BYTES:
        raise CliError(f"The {what} '{shown}' is larger than "
                       f"{MAX_FILE_BYTES // (1024 * 1024)} MB.")
    return data


def _write_atomic(path: Path, write: Callable[[io.BufferedWriter], None], what: str) -> None:
    """Write through a temporary file in the target folder, then replace the target."""
    target = path.resolve()
    try:
        fd, temp_name = tempfile.mkstemp(prefix=".spc-", suffix=".tmp", dir=str(target.parent))
    except OSError as exc:
        raise CliError(f"The {what} '{console_path(path)}' could not be written: "
                       f"{console_text(exc.strerror or exc)}.") from None
    try:
        try:
            handle = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)   # not owned by a file object yet
            raise
        with handle:
            write(handle)
        os.replace(temp_name, str(target))
    except OSError as exc:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise CliError(f"The {what} '{console_path(path)}' could not be written: "
                       f"{console_text(exc.strerror or exc)}.") from None
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def _width(text: str) -> int:
    """Console columns a text takes: combining marks none, wide characters two."""
    return sum(0 if unicodedata.combining(ch) else
               2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _cut(text: str, limit: int) -> str:
    if _width(text) <= limit:
        return text
    out = ""
    for ch in text:
        if _width(out + ch) > limit - 1:
            break
        out += ch
    return out + "…"


def format_table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Aligned console lines for :func:`app.reporting.study_pdf.summary_table` output."""
    cells = [[_cut(str(c), CONSOLE_COLUMN_LIMIT) for c in row] for row in [header, *rows]]
    widths = [max(_width(row[i]) for row in cells) for i in range(len(header))]
    lines = []
    for n, row in enumerate(cells):
        parts = []
        for i, cell in enumerate(row):
            pad = " " * (widths[i] - _width(cell))
            parts.append(pad + cell if i in _NUMERIC_COLUMNS else cell + pad)
        lines.append("  ".join(parts).rstrip())
        if n == 0:
            lines.append("  ".join("-" * w for w in widths))
    return lines


def _summary_csv(study) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(SUMMARY_KEYS)
    for row in summary_rows(study):
        writer.writerow([csv_cell(row.get(key)) for key in SUMMARY_KEYS])
    return buf.getvalue().encode("utf-8-sig")


def _make_safe_streams() -> None:
    """Never fail on a character the console cannot encode (cp1252, cp850 ...)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError, io.UnsupportedOperation):
            pass


def _say(stream: TextIO, text: str) -> None:
    try:
        stream.write(text + "\n")
        stream.flush()
    except UnicodeEncodeError:  # a stream that could not be reconfigured
        encoding = getattr(stream, "encoding", None) or "ascii"
        stream.write(text.encode(encoding, "replace").decode(encoding, "replace") + "\n")
    except (OSError, ValueError):  # closed or broken pipe: nothing more to say
        pass


def _err(text: str) -> None:
    _say(sys.stderr, text)


def _out(text: str) -> None:
    _say(sys.stdout, text)


def _print_warnings(items: Sequence[str], lang: str = DEFAULT_LANG) -> None:
    """The first loader warnings (most important first); the count of the rest.

    "See the report" only when the report lists every warning not printed here
    (decision F3); otherwise how many are in neither.
    """
    for item in items[:MAX_CONSOLE_WARNINGS]:
        _err(f"warning: {console_text(item)}")
    more = len(items) - MAX_CONSOLE_WARNINGS
    if more > 0:
        _, not_in_report = listed_warnings(items, lang)
        if not_in_report:
            _err("warning: " + t("cli.more_warnings.partly", lang, more=more,
                                 not_in_report=not_in_report))
        else:
            _err("warning: " + t("cli.more_warnings", lang, more=more))


def _is_glyph_warning(message: warnings.WarningMessage) -> bool:
    text = str(message.message)
    return "Glyph" in text and "missing" in text


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------
class _Parser(argparse.ArgumentParser):
    """argparse with a one-line error message (the usage stays behind ``--help``)."""

    def error(self, message: str):  # type: ignore[override]
        _err(f"{self.prog}: error: {console_text(message)} (see '{self.prog} --help')")
        raise SystemExit(EXIT_USAGE)


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: '{text}'") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog=PROG,
        description="Process capability studies from a customer's measurement file.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=_Parser)
    commands.required = True
    study = commands.add_parser(
        "study",
        help="analyse every characteristic of a file and write one PDF report",
        description=(
            "Read a wide measurement table (one column per characteristic) and its "
            "specification table, run a capability study and write one PDF report. "
            "Exit code 0: all characteristics analysed; 1: report written but at least "
            "one characteristic could not be analysed; 2: input, usage or write error."
        ),
        allow_abbrev=False,
    )
    study.add_argument("data", metavar="DATA",
                       help="measurement file (.xlsx, .xlsm, .csv, .tsv, .txt)")
    study.add_argument("--specs", metavar="FILE",
                       help="specification table file (needed for CSV data; default: the "
                            "Specs sheet of the workbook)")
    study.add_argument("--sheet", metavar="NAME",
                       help="data sheet (default: the first sheet that is not the specification sheet)")
    study.add_argument("--specs-sheet", metavar="NAME", default="Specs",
                       help="specification sheet name (default: %(default)s)")
    study.add_argument("--subgroup-size", metavar="N", type=_positive_int,
                       default=StudyOptions().subgroup_size,
                       help="subgroup size where the specification table gives none "
                            "(default: %(default)s)")
    study.add_argument("--rules", choices=[r.value for r in RuleSet],
                       default=StudyOptions().rule_set.value,
                       help="run rules for the control charts (default: %(default)s)")
    study.add_argument("--unordered", action="store_true",
                       help="the measurements are not in production order (no control "
                            "chart, Pp/Ppk only)")
    study.add_argument("--out", metavar="REPORT.pdf",
                       help="report file (default: <DATA name>_study.pdf next to DATA)")
    study.add_argument("--summary", metavar="SUMMARY.csv",
                       help="also write the summary table as CSV (UTF-8, decimal point)")
    study.add_argument("--title", metavar="TEXT", help="report title")
    study.add_argument("--part-id", metavar="TEXT", help="part number on the cover")
    study.add_argument("--customer", metavar="TEXT", help="customer on the cover")
    study.add_argument("--prepared-by", metavar="TEXT", help="author on the cover")
    study.add_argument("--lang", choices=list(LANGS), default=DEFAULT_LANG,
                       help="language of the report and of the summary printed here "
                            "(default: %(default)s). The CSV summary keeps its columns, "
                            "status codes and decimal point; error messages and the "
                            "loader's notes stay in English")
    study.add_argument("--calculations", action="store_true",
                       help="add each characteristic's calculations table")
    study.add_argument("--quiet", action="store_true",
                       help="print nothing on standard output; errors, warnings about the "
                            "file and the count of characteristics that could not be "
                            "analysed still go to standard error")
    return parser


# ---------------------------------------------------------------------------
# The study command
# ---------------------------------------------------------------------------
def _run_study_command(args: argparse.Namespace) -> int:
    for flag, value in (("--specs", args.specs), ("--out", args.out), ("--summary", args.summary),
                        ("DATA", args.data)):
        if value is not None and not str(value).strip():
            raise CliError(f"{flag} was given an empty file name.")
    data_path = Path(args.data)
    specs_path = Path(args.specs) if args.specs is not None else None
    inputs = [p for p in (data_path, specs_path) if p is not None]

    data = _read_input(data_path, "data file")
    specs_data = _read_input(specs_path, "specification file") if specs_path else None

    try:
        out_path = Path(args.out) if args.out is not None else default_report_path(data_path)
    except (OSError, ValueError) as exc:
        raise CliError(f"No report path could be made from '{console_path(data_path)}': "
                       f"{console_text(getattr(exc, 'strerror', None) or exc)}.") from None
    _check_output(out_path, "report", inputs)
    summary_path: Optional[Path] = None
    if args.summary is not None:
        summary_path = _check_output(Path(args.summary), "summary", inputs)
        if _same_file(summary_path, out_path):
            raise CliError("The report and the summary cannot be the same file.")

    # Warnings from reading the customer's file are shown even with --quiet,
    # like the loader's own warnings; also when the loader fails, before the error.
    with warnings.catch_warnings(record=True) as caught_loading:
        warnings.simplefilter("always")
        try:
            study_input = load_study(
                data,
                data_path.name,
                sheet=args.sheet,
                specs_data=specs_data,
                specs_filename=specs_path.name if specs_path else "",
                specs_sheet=args.specs_sheet,
            )
        except Exception:
            _report_caught(caught_loading, quiet=False)
            raise
    _report_caught(caught_loading, quiet=False)
    _print_warnings(list(study_input.warnings), args.lang)
    if not study_input.ok or study_input.frame is None:
        raise CliError(console_text(study_input.error or "The study could not be read."))

    lang = args.lang
    options = StudyOptions(
        subgroup_size=args.subgroup_size,
        rule_set=RuleSet(args.rules),
        time_ordered=not args.unordered,
        lang=lang,
    )
    meta = StudyMeta(title=args.title, part_id=args.part_id, customer=args.customer,
                     prepared_by=args.prepared_by)
    if not args.quiet:
        k = len(study_input.specs)
        _err(t("cli.progress.one" if k == 1 else "cli.progress.many", lang, k=k))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        study = run_study(study_input.frame, study_input.specs, options,
                          source_name=study_input.source_name or data_path.name)
        pdf = build_study_pdf_bytes(study, meta, include_calculations=args.calculations,
                                    warnings=study_input.warnings, lang=lang)
    _report_caught(caught, args.quiet)

    # The summary bytes are made before anything is written, so a problem there
    # never leaves a report without its summary.
    csv_bytes = _summary_csv(study) if summary_path is not None else b""
    _write_atomic(out_path, lambda handle: handle.write(pdf), "report")
    if summary_path is not None:
        try:
            _write_atomic(summary_path, lambda handle: handle.write(csv_bytes), "summary")
        except CliError as exc:
            raise CliError(f"{exc} The report was written to "
                           f"'{console_path(out_path.resolve())}'.") from None

    if not args.quiet:
        header, rows = summary_table(study, lang)
        for line in format_table(header, rows):
            _out(line)
        _out("")
        _out(t("cli.report", lang, path=console_path(out_path.resolve())))
        if summary_path is not None:
            _out(t("cli.summary", lang, path=console_path(summary_path.resolve())))

    failed = sum(1 for r in study.results if r.status is StudyStatus.FAILED)
    if not study.ok and not failed:   # nothing to analyse: a report, but not a success
        _err(console_text(study.error or t("cli.nothing", lang)))
        return EXIT_PARTIAL
    if failed:
        _err(t("cli.failed", lang, failed=failed, total=len(study.results)))
        return EXIT_PARTIAL
    return EXIT_OK


def _report_caught(caught: Sequence[warnings.WarningMessage], quiet: bool) -> None:
    """Python warnings raised while analysing, as notes instead of raw tracebacks."""
    glyphs = sum(1 for w in caught if _is_glyph_warning(w))
    if glyphs and not quiet:
        _err("note: some characters in names or units are not in the report font; "
             "they are shown as [U+XXXX] codes or boxes.")
    seen: set[str] = set()
    for w in caught:
        if _is_glyph_warning(w):
            continue
        text = f"{w.category.__name__}: {w.message}"
        if text in seen:
            continue
        seen.add(text)
        if not quiet:
            _err(f"note: {console_text(text)}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line; returns the exit code (see the module docstring)."""
    _make_safe_streams()
    try:
        return _main(argv)
    except KeyboardInterrupt:
        _err("Interrupted.")
        return EXIT_INTERRUPTED


def _main(argv: Optional[Sequence[str]]) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:  # --help (0) or an argument error (2, already printed)
        code = exc.code
        return code if isinstance(code, int) else (EXIT_OK if code is None else EXIT_USAGE)
    try:
        if args.command == "study":
            return _run_study_command(args)
        _err(f"{PROG}: error: unknown command")  # pragma: no cover - argparse rejects it
        return EXIT_USAGE
    except CliError as exc:  # parts from files are cleaned where the message is built
        _err(f"error: {console_path(exc)}")
        return EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - last guard: one line, no traceback
        _err(_unexpected(exc))
        return EXIT_USAGE


def _unexpected(exc: BaseException) -> str:
    """The one-line message for an unexpected error; names the type when there is no message."""
    text = console_text(exc)
    if not text.strip():
        return f"error: unexpected {type(exc).__name__} (no details given)."
    return f"error: unexpected {type(exc).__name__}: {text}"


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
