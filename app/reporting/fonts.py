"""Unicode font for the PDF reports: DejaVu Sans, as bundled with matplotlib.

ReportLab's built-in Helvetica only covers WinAnsi, so Turkish letters (ı, ğ,
ş, İ) and signs such as σ, ≥ or − come out wrong. matplotlib already ships the
DejaVu Sans TrueType files, so the reports embed those; nothing is downloaded
and no font file is added to the repository.

:func:`register_fonts` is called by the report builders before they create any
style, not at import time, so a missing font file only breaks the reports that
need it.
"""

from __future__ import annotations

import os
import threading

__all__ = [
    "FONT_REGULAR",
    "FONT_BOLD",
    "FONT_OBLIQUE",
    "FONT_BOLD_OBLIQUE",
    "FONT_FAMILY",
    "font_directory",
    "register_fonts",
]

FONT_REGULAR = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
FONT_OBLIQUE = "DejaVuSans-Oblique"
FONT_BOLD_OBLIQUE = "DejaVuSans-BoldOblique"
#: Family name under which ``<b>`` and ``<i>`` in a Paragraph pick the right face.
FONT_FAMILY = FONT_REGULAR

#: Registered face name -> file name in matplotlib's ``fonts/ttf`` directory.
_FILES = {
    FONT_REGULAR: "DejaVuSans.ttf",
    FONT_BOLD: "DejaVuSans-Bold.ttf",
    FONT_OBLIQUE: "DejaVuSans-Oblique.ttf",
    FONT_BOLD_OBLIQUE: "DejaVuSans-BoldOblique.ttf",
}

_registered = False
_lock = threading.Lock()


def font_directory() -> str:
    """matplotlib's bundled TrueType directory (``matplotlib.get_data_path()/fonts/ttf``)."""
    import matplotlib

    return os.path.join(matplotlib.get_data_path(), "fonts", "ttf")


def register_fonts() -> None:
    """Register the four DejaVu Sans faces and their family with ReportLab.

    Idempotent and thread-safe: later calls do nothing. Raises ``RuntimeError`` with a plain
    message when a font file is missing or cannot be read.
    """
    global _registered
    if _registered:
        return
    with _lock:  # one thread registers; the others wait and then return
        if _registered:
            return
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        directory = font_directory()
        missing = [f for f in _FILES.values() if not os.path.isfile(os.path.join(directory, f))]
        if missing:
            raise RuntimeError(
                "The PDF report needs the DejaVu Sans font that comes with matplotlib, but "
                f"{', '.join(missing)} was not found in {directory}. Reinstall matplotlib."
            )
        for name, filename in _FILES.items():
            path = os.path.join(directory, filename)
            try:
                pdfmetrics.registerFont(TTFont(name, path))
            except Exception as exc:  # a damaged file: say which one, not a parser traceback
                raise RuntimeError(
                    f"The font file {path} could not be read ({exc}). Reinstall matplotlib."
                ) from exc
        pdfmetrics.registerFontFamily(
            FONT_FAMILY,
            normal=FONT_REGULAR,
            bold=FONT_BOLD,
            italic=FONT_OBLIQUE,
            boldItalic=FONT_BOLD_OBLIQUE,
        )
        _registered = True
