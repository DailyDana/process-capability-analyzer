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

import string
from math import isinf, isnan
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


def _fields(template: str) -> frozenset:
    return frozenset(f for _, f, _, _ in _FORMATTER.parse(template) if f is not None)


_FORMATTER = string.Formatter()
#: Placeholder names of every template, per language (read-only, built once).
_FIELDS: Mapping[str, Mapping[str, frozenset]] = {
    lang: {key: _fields(value) for key, value in catalog.items()}
    for lang, catalog in _CATALOGS.items()
}


def check_lang(lang: str) -> str:
    """``lang`` itself when it is a supported language.

    Raises ``ValueError`` for any other value (``None`` and ``""`` included).
    """
    _catalog(lang)
    return lang


def t(key: str, lang: str = DEFAULT_LANG, /, **params: object) -> str:
    """The text of ``key`` in ``lang``, with ``params`` filled into its placeholders.

    Raises ``ValueError`` for an unknown language, ``KeyError`` for an unknown
    key or a placeholder left without a value, and ``TypeError`` for a
    parameter the template does not use (a misspelt name would otherwise be
    dropped silently). Parameter values are inserted as they are; braces in
    them are not interpreted.
    """
    template = _catalog(lang)[key]
    extra = set(params) - _FIELDS[lang][key]
    if extra:
        raise TypeError(
            f"Text {key!r} has no placeholder(s) {', '.join(sorted(extra))}."
        )
    return template.format(**params)


def has_key(key: str) -> bool:
    """Whether ``key`` exists in the catalogue (every language has the same keys)."""
    return key in _CATALOGS[DEFAULT_LANG]


def _decimal(text: str, lang: str) -> str:
    _catalog(lang)  # reject an unknown language
    return text.replace(".", ",") if lang == "tr" else text


def _special(x: Optional[float], lang: str) -> Optional[str]:
    """The one spelling of a value that is not an ordinary number, else ``None``.

    ``None`` -> the catalogue's "n/a" (``term.na``); ``+inf`` / ``-inf`` with
    an explicit sign (as the interpretation texts always wrote it); NaN ->
    ``nan``. The same in every formatter and language.
    """
    _catalog(lang)
    if x is None:
        return t("term.na", lang)
    if isinf(x):
        return "+inf" if x > 0 else "-inf"
    if isnan(x):
        return "nan"
    return None


def _no_negative_zero(text: str) -> str:
    """``-0`` / ``-0.00`` (a tiny negative rounded away) without its sign."""
    if text.startswith("-") and not any(c in "123456789" for c in text):
        return text[1:]
    return text


def fmt_num(x: Optional[float], decimals: int, lang: str = DEFAULT_LANG) -> str:
    """``x`` with a fixed number of decimals and no thousands separator.

    ``fmt_num(1.33, 4) == "1.3300"``; ``fmt_num(1.33, 4, "tr") == "1,3300"``.
    ``None``, infinities and NaN as in :func:`_special`; ``-0.00`` is written
    ``0.00``. Raises ``ValueError`` for an unknown language.
    """
    special = _special(x, lang)
    if special is not None:
        return special
    return _decimal(_no_negative_zero(f"{x:.{int(decimals)}f}"), lang)


def fmt_spec(x: Optional[float], spec: str, lang: str = DEFAULT_LANG) -> str:
    """``format(x, spec)`` with the language's decimal mark.

    For an ordinary number the English result is exactly ``format(x, spec)``
    (apart from a rounded-away negative zero, ``-0.00`` -> ``0.00``); in
    Turkish the decimal point becomes a comma (``1.33`` -> ``1,33``,
    ``1.2e+03`` -> ``1,2e+03``). ``None`` is the catalogue's "n/a";
    infinities are ``+inf`` / ``-inf``; NaN is ``nan``.

    Raises ``ValueError`` for an unknown language and for a format spec with
    a thousands separator (``,``) or a percent type (``%``): the first is
    ambiguous next to a decimal comma, the second has its own function
    (:func:`fmt_pct`).
    """
    if "," in spec or "%" in spec:
        raise ValueError(
            f"Format spec {spec!r} is not supported: no thousands separator, "
            "and use fmt_pct for percentages."
        )
    special = _special(x, lang)
    if special is not None:
        return special
    return _decimal(_no_negative_zero(format(x, spec)), lang)


def fmt_pct(x: Optional[float], decimals: int = 0, lang: str = DEFAULT_LANG) -> str:
    """A FRACTION as a percentage: ``fmt_pct(0.15) == "15%"``, ``fmt_pct(0.15, 0, "tr") == "%15"``.

    The number is ``x * 100`` with ``decimals`` decimals, the same arithmetic
    as an ``f"{x * 100:.0f}%"`` expression; a rounded-away negative zero has
    no sign (``%0``, not ``%-0``). ``None`` is "n/a" without a percent sign;
    infinities and NaN take the sign (``+inf%`` / ``%+inf``). Raises
    ``ValueError`` for an unknown language.
    """
    special = _special(x, lang)
    if special is not None:
        if x is None:
            return special
        number = special
    else:
        number = _decimal(_no_negative_zero(f"{x * 100:.{int(decimals)}f}"), lang)
    return f"%{number}" if lang == "tr" else f"{number}%"
