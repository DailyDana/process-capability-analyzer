"""Message catalogue with an explicit language parameter.

Every user-facing sentence of the interpretation engine and the analysis and
study services lives in one catalogue per language (``catalog_en``,
``catalog_tr``) under a stable key. Callers pass the language explicitly:
there is no module-level "current language", no environment variable and no
global, so two sessions (or two reports) can never leak a language into each
other.

Keys follow the code that produced the text: ``concl.<code>`` for statistical
conclusions, ``rec.<code>`` for recommendations, ``<prefix>.<code>.<variant>``
when one code has more than one wording, and ``term.*`` for fragments that are
embedded in other sentences (category names, side names, placeholder words).

Numbers enter the sentences as already formatted strings:

* :func:`fmt_spec` keeps the engine's own format specs (``.3g``, ``g``,
  ``.3f``) and only swaps the decimal point for a comma in Turkish;
* :func:`fmt_num` is for fixed decimals;
* :func:`fmt_pct` writes a percentage the way each language does
  (``15%`` in English, ``%15`` in Turkish).
"""

from __future__ import annotations

from math import isinf
from typing import Mapping, Optional

from app.i18n import catalog_en, catalog_tr

__all__ = [
    "LANGS",
    "DEFAULT_LANG",
    "t",
    "has_key",
    "check_lang",
    "fmt_num",
    "fmt_spec",
    "fmt_pct",
]

LANGS: tuple[str, ...] = ("en", "tr")
DEFAULT_LANG = "en"

_CATALOGS: Mapping[str, Mapping[str, str]] = {
    "en": catalog_en.CATALOG,
    "tr": catalog_tr.CATALOG,
}


def _catalog(lang: str) -> Mapping[str, str]:
    try:
        return _CATALOGS[lang]
    except (KeyError, TypeError):
        raise ValueError(
            f"Unknown language {lang!r}; expected one of {', '.join(LANGS)}."
        ) from None


def check_lang(lang: str) -> str:
    """``lang`` itself when it is a supported language, else ``ValueError``."""
    _catalog(lang)
    return lang


def t(key: str, lang: str = DEFAULT_LANG, /, **params: object) -> str:
    """The text of ``key`` in ``lang``, with ``params`` filled into its placeholders.

    Raises ``ValueError`` for an unknown language and ``KeyError`` for an
    unknown key (or a placeholder left without a value).
    """
    template = _catalog(lang)[key]
    return template.format(**params)


def has_key(key: str) -> bool:
    """Whether ``key`` exists in the catalogue (every language has the same keys)."""
    return key in _CATALOGS[DEFAULT_LANG]


def _decimal(text: str, lang: str) -> str:
    _catalog(lang)  # reject an unknown language
    return text.replace(".", ",") if lang == "tr" else text


def fmt_num(x: float, decimals: int, lang: str = DEFAULT_LANG) -> str:
    """``x`` with a fixed number of decimals and no thousands separator.

    ``fmt_num(1.33, 4) == "1.3300"``; ``fmt_num(1.33, 4, "tr") == "1,3300"``.
    """
    return _decimal(f"{x:.{int(decimals)}f}", lang)


def fmt_spec(x: Optional[float], spec: str, lang: str = DEFAULT_LANG) -> str:
    """``format(x, spec)`` with the language's decimal mark.

    In English the result is exactly ``format(x, spec)``; in Turkish the
    decimal point becomes a comma (``1.33`` -> ``1,33``, ``1.2e+03`` ->
    ``1,2e+03``). ``None`` is the catalogue's "n/a"; infinities are left as
    ``format`` writes them (``inf``, ``-inf``).
    """
    if x is None:
        return t("term.na", lang)
    if isinf(x):
        _catalog(lang)
        return format(x, spec)
    return _decimal(format(x, spec), lang)


def fmt_pct(x: float, decimals: int = 0, lang: str = DEFAULT_LANG) -> str:
    """A fraction as a percentage: ``fmt_pct(0.15) == "15%"``, ``fmt_pct(0.15, 0, "tr") == "%15"``.

    The number is ``x * 100`` with ``decimals`` decimals, the same arithmetic
    as an ``f"{x * 100:.0f}%"`` expression.
    """
    number = _decimal(f"{x * 100:.{int(decimals)}f}", lang)
    return f"%{number}" if lang == "tr" else f"{number}%"
