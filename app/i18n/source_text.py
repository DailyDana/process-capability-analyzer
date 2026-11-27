"""Free texts of the calculation layers in the report's language.

The capability layer writes some texts without a code: the caveats of the
Cpk confidence interval (``CpkConfidenceInterval.caveats``), the normality
note (``NormalityResult.note``) and the messages of the reliability warnings
(``ReliabilityWarning.message``, which do have a code but carry numbers).
Those layers stay as they are (they are validated and language-free); the
report translates their texts here.

Each known English source text is a template in the English catalogue
(``src.*`` and ``warn.<code>``, copied from the calculation layer). The
template is read as a pattern: its fixed text must match exactly, its
placeholders capture what the source filled in. The Turkish template of the
same key is then filled with the captured values; a captured number keeps its
digits and only takes the decimal comma (``p=0.0123`` -> ``p=0,0123``).

A text that matches no template is returned unchanged (and the function says
so): when a calculation layer gains a new text, it stays English in a Turkish
report until its template is added here. Nothing is guessed.
"""

from __future__ import annotations

import re
import string
from typing import Callable, Mapping, Optional

from app.i18n import DEFAULT_LANG, catalog_en, check_lang, t

__all__ = ["SOURCE_KEYS", "localize_source_text", "match_english"]

_FORMATTER = string.Formatter()
#: Keys whose English value is the text of a calculation layer (the patterns).
SOURCE_KEYS: tuple[str, ...] = tuple(
    key for key in catalog_en.CATALOG
    if key.startswith("src.") or (key.startswith("warn.") and not key.startswith("warn.detail"))
)

_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


def _pattern(template: str) -> "re.Pattern[str]":
    parts = []
    seen: set[str] = set()
    for literal, field, _, _ in _FORMATTER.parse(template):
        parts.append(re.escape(literal))
        if field is None:
            continue
        if field in seen:  # the same placeholder twice: the same text twice
            parts.append(f"(?P={field})")
        else:
            seen.add(field)
            parts.append(f"(?P<{field}>.*?)")
    return re.compile("".join(parts), re.DOTALL)


#: key -> compiled pattern of its English template (read-only, built once).
_PATTERNS: Mapping[str, "re.Pattern[str]"] = {
    key: _pattern(catalog_en.CATALOG[key]) for key in SOURCE_KEYS
}
_DETAIL_PATTERN = _pattern(catalog_en.CATALOG["warn.detail"])
_DETAIL_ITEMS = {
    key: _pattern(catalog_en.CATALOG[key])
    for key in ("warn.detail.location", "warn.detail.dispersion", "warn.detail.rules")
}


def match_english(key: str, text: str) -> Optional[dict[str, str]]:
    """The placeholder values with which the English template of ``key`` makes ``text``.

    ``None`` when the English template does not make ``text``. For a text an
    English template wrote, so that the same values can fill the template in
    another language.
    """
    pattern = _PATTERNS.get(key) or _pattern(catalog_en.CATALOG[key])
    match = pattern.fullmatch(str(text))
    return None if match is None else match.groupdict()


def _number(value: str, lang: str) -> str:
    """A captured number with the language's decimal mark; any other text unchanged."""
    if _NUMBER.fullmatch(value) and lang == "tr":
        return value.replace(".", ",")
    return value


def _detail(value: str, lang: str) -> Optional[str]:
    """The stability detail of ``warn.unstable_process`` (`` (location chart: N1; ...)``)."""
    if value == "":
        return ""
    whole = _DETAIL_PATTERN.fullmatch(value)
    if whole is None:
        return None
    items = []
    for item in whole.group("items").split("; "):
        for key, pattern in _DETAIL_ITEMS.items():
            match = pattern.fullmatch(item)
            if match is not None:
                items.append(t(key, lang, rules=match.group("rules")))
                break
        else:
            return None
    return t("warn.detail", lang, items="; ".join(items))


#: Placeholders whose captured text is translated rather than taken as it is.
_SPECIAL: Mapping[str, Callable[[str, str], Optional[str]]] = {"detail": _detail}


def localize_source_text(text: str, lang: str = DEFAULT_LANG) -> tuple[str, bool]:
    """``text`` (an English source text) in ``lang``, and whether it was recognised.

    English returns ``(text, True)`` for a known text, ``(text, False)`` for an
    unknown one; the text itself is never changed in English. In another
    language a known text is rebuilt from that language's template (numbers
    keep their digits, with the language's decimal mark); an unknown text is
    returned as it is with ``False``. Raises ``ValueError`` for an unknown
    language.
    """
    check_lang(lang)
    text = str(text)
    for key, pattern in _PATTERNS.items():
        match = pattern.fullmatch(text)
        if match is None:
            continue
        if lang == DEFAULT_LANG:
            return text, True
        params = {}
        for name, value in match.groupdict().items():
            special = _SPECIAL.get(name)
            converted = special(value, lang) if special else _number(value, lang)
            if converted is None:
                break
            params[name] = converted
        else:
            return t(key, lang, **params), True
    return text, False
