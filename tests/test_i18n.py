"""The message catalogue: both languages complete, consistent and well formed.

The English catalogue is the original wording (frozen by the golden files);
the Turkish one must offer the same keys with the same placeholders, contain
no English words, and use the decimal comma. Number formatting is checked
against Python's own ``format`` so the English output cannot drift.
"""

from __future__ import annotations

import math
import re
import string

import pytest

from app import i18n
from app.i18n import (
    DEFAULT_LANG,
    LANGS,
    catalog_en,
    catalog_tr,
    check_lang,
    fmt_num,
    fmt_pct,
    fmt_spec,
    has_key,
    t,
)

EN = catalog_en.CATALOG
TR = catalog_tr.CATALOG

#: English words that must never appear (as words) in Turkish text. Abbreviations
#: and names kept in Turkish (Cp, Cpk, Pp, Ppk, PPM, I-MR, Nelson, Western
#: Electric, Anderson-Darling, sigma, USL, LSL, ...) are not on the list.
#: The first line is the plan's list; the second adds the English names of the
#: capability categories, which enter the headline through a placeholder.
BANNED_WORDS = (
    "the", "is", "are", "of", "and", "with", "from", "for", "does", "this", "that",
    "process", "stable", "unstable", "capable", "subgroup", "reading", "upper",
    "lower", "only", "rules",
    "inadequate", "marginal", "excellent", "undefined",
)
BANNED_RE = re.compile(r"\b(" + "|".join(BANNED_WORDS) + r")\b", re.IGNORECASE)

_FORMATTER = string.Formatter()


def placeholders(template: str) -> set[str]:
    return {field for _, field, _, _ in _FORMATTER.parse(template) if field is not None}


def literal_text(template: str) -> str:
    return "".join(literal for literal, _, _, _ in _FORMATTER.parse(template))


class TestCatalogues:
    def test_languages(self) -> None:
        assert LANGS == ("en", "tr")
        assert DEFAULT_LANG == "en"

    def test_same_keys(self) -> None:
        assert set(EN) == set(TR), (sorted(set(EN) - set(TR)), sorted(set(TR) - set(EN)))

    @pytest.mark.parametrize("key", sorted(EN))
    def test_same_placeholders(self, key: str) -> None:
        assert placeholders(EN[key]) == placeholders(TR[key]), key

    @pytest.mark.parametrize("key", sorted(EN))
    def test_placeholders_are_named(self, key: str) -> None:
        for template in (EN[key], TR[key]):
            for field in placeholders(template):
                assert field.isidentifier(), (key, field)

    @pytest.mark.parametrize("lang", LANGS)
    def test_no_empty_values(self, lang: str) -> None:
        catalog = EN if lang == "en" else TR
        empty = [k for k, v in catalog.items() if not isinstance(v, str) or not v.strip()]
        assert not empty

    def test_turkish_has_no_english_words(self) -> None:
        hits = {
            key: BANNED_RE.findall(literal_text(value))
            for key, value in TR.items()
            if BANNED_RE.search(literal_text(value))
        }
        assert not hits

    def test_turkish_uses_the_decimal_comma(self) -> None:
        dotted = [k for k, v in TR.items() if re.search(r"\d\.\d", literal_text(v))]
        assert not dotted

    def test_turkish_differs_from_english(self) -> None:
        # Fragments that are the same in both languages (abbreviations, names).
        same_by_design = {
            "term.limit.lsl", "term.limit.usl", "term.limit.nominal", "term.chart.imr",
            "phase.left_out_item", "warn.detail",
        }
        same = [k for k in EN if EN[k] == TR[k] and k not in same_by_design]
        assert not same


class TestLookup:
    def test_default_language_is_english(self) -> None:
        assert t("analysis.err.non_finite") == EN["analysis.err.non_finite"]

    def test_parameters_are_filled_in(self) -> None:
        assert t("study.err.column_missing", "en", name="Çap") == "Column 'Çap' was not found in the data."
        assert t("study.err.column_missing", "tr", name="D1") == TR["study.err.column_missing"].format(name="D1")
        assert "D1" in t("study.err.column_missing", "tr", name="D1")

    def test_braces_in_parameters_are_not_reinterpreted(self) -> None:
        assert t("study.err.duplicate", "en", name="{x}") == "Duplicate characteristic '{x}'."

    def test_unknown_key(self) -> None:
        with pytest.raises(KeyError):
            t("no.such.key")
        with pytest.raises(KeyError):
            t("no.such.key", "tr")

    def test_missing_parameter(self) -> None:
        with pytest.raises(KeyError):
            t("study.err.column_missing", "en")

    def test_unknown_parameter(self) -> None:
        """A parameter the template does not use is an error, not silently dropped."""
        with pytest.raises(TypeError):
            t("concl.process_stable", "tr", extra=1)
        with pytest.raises(TypeError):
            t("study.err.column_missing", "en", name="A", nmae="A")

    @pytest.mark.parametrize("bad", ["de", "EN", "", None])
    def test_unknown_language(self, bad) -> None:
        with pytest.raises(ValueError):
            t("analysis.err.non_finite", bad)
        with pytest.raises(ValueError):
            check_lang(bad)
        with pytest.raises(ValueError):
            fmt_num(1.0, 2, bad)
        with pytest.raises(ValueError):
            fmt_spec(1.0, ".3g", bad)
        with pytest.raises(ValueError):
            fmt_pct(0.5, 0, bad)

    def test_check_lang_returns_the_language(self) -> None:
        assert [check_lang(lang) for lang in LANGS] == list(LANGS)

    def test_has_key(self) -> None:
        assert has_key("concl.process_stable")
        assert not has_key("concl.no_such_code")

    def test_no_language_state(self) -> None:
        """A Turkish call leaves nothing behind: the next default call is English."""
        t("concl.process_stable", "tr")
        fmt_spec(1.5, ".3g", "tr")
        assert t("concl.process_stable") == EN["concl.process_stable"]
        assert fmt_spec(1.5, ".3g") == "1.5"
        state = {
            name for name, value in vars(i18n).items()
            if not name.startswith("__") and isinstance(value, (str, list, dict, set))
        }
        # The only data the module holds: the default and the read-only catalogues.
        assert state == {"DEFAULT_LANG", "_CATALOGS", "_FIELDS"}, state
        assert tuple(i18n._CATALOGS) == LANGS


class TestNumbers:
    def test_fmt_num(self) -> None:
        assert fmt_num(1.33, 4) == "1.3300"
        assert fmt_num(1.33, 4, "tr") == "1,3300"
        assert fmt_num(-0.5, 2, "tr") == "-0,50"
        assert fmt_num(12345.678, 2, "tr") == "12345,68"  # no thousands separator
        assert fmt_num(7.0, 0, "tr") == "7"

    @pytest.mark.parametrize("spec", [".3g", "g", ".3f", ".0f"])
    @pytest.mark.parametrize("x", [0.0, 1.0, 1.33, -0.6512, 1234.5, 1.0e-7, 98765432.1, 2.5])
    def test_fmt_spec_english_is_format(self, x: float, spec: str) -> None:
        assert fmt_spec(x, spec) == format(x, spec)
        assert fmt_spec(x, spec, "tr") == format(x, spec).replace(".", ",")

    def test_fmt_spec_examples(self) -> None:
        assert fmt_spec(1.33, ".3g", "tr") == "1,33"
        assert fmt_spec(1234.5, ".2g", "tr") == "1,2e+03"
        assert fmt_spec(None, ".3g") == "n/a"
        assert fmt_spec(None, ".3g", "tr") == TR["term.na"]
        assert fmt_spec(math.inf, ".3g", "tr") == "+inf"
        assert fmt_spec(-math.inf, ".3g", "tr") == "-inf"


#: English output pinned to what the code printed before the catalogue
#: (``format(x, spec)`` and f-strings, typed out here, not recomputed).
#: Columns: ``.3g``, ``g``, ``.3f``, ``.0f``.
OLD_ENGLISH_SPEC = [
    (math.nan, ("nan", "nan", "nan", "nan")),
    (math.inf, ("inf", "inf", "inf", "inf")),
    (-math.inf, ("-inf", "-inf", "-inf", "-inf")),
    (-0.0, ("-0", "-0", "-0.000", "-0")),
    (-0.0001, ("-0.0001", "-0.0001", "-0.000", "-0")),
    (0.0, ("0", "0", "0.000", "0")),
    (1.33, ("1.33", "1.33", "1.330", "1")),
    (-0.6512, ("-0.651", "-0.6512", "-0.651", "-1")),
    (1234.5, ("1.23e+03", "1234.5", "1234.500", "1234")),
]
#: Columns: ``fmt_num(x, 0)``, ``fmt_num(x, 2)``, ``fmt_pct(x, 0)``.
OLD_ENGLISH_NUM_PCT = [
    (math.nan, "nan", "nan", "nan%"),
    (math.inf, "inf", "inf", "inf%"),
    (-math.inf, "-inf", "-inf", "-inf%"),
    (-0.0, "-0", "-0.00", "-0%"),
    (-0.0001, "-0", "-0.00", "-0%"),
    (0.0, "0", "0.00", "0%"),
    (1.33, "1", "1.33", "133%"),
    (-0.6512, "-1", "-0.65", "-65%"),
    (1234.5, "1234", "1234.50", "123450%"),
]


class TestEnglishIsTheOldOutput:
    """English special values are spelled exactly as before the catalogue."""

    @pytest.mark.parametrize("x,expected", OLD_ENGLISH_SPEC)
    def test_fmt_spec(self, x: float, expected: tuple) -> None:
        got = tuple(fmt_spec(x, spec) for spec in (".3g", "g", ".3f", ".0f"))
        assert got == expected

    @pytest.mark.parametrize("x,num0,num2,pct0", OLD_ENGLISH_NUM_PCT)
    def test_fmt_num_and_pct(self, x: float, num0: str, num2: str, pct0: str) -> None:
        assert (fmt_num(x, 0), fmt_num(x, 2), fmt_pct(x, 0)) == (num0, num2, pct0)

    def test_none(self) -> None:
        assert fmt_spec(None, ".3g") == "n/a"
        with pytest.raises(TypeError):
            fmt_num(None, 2)
        with pytest.raises(TypeError):
            fmt_pct(None, 0)

    def test_engine_sentences_keep_their_signed_infinity(self) -> None:
        from app.interpret.engine import _fmt

        assert (_fmt(math.inf), _fmt(-math.inf), _fmt(None), _fmt(1.33)) == ("+inf", "-inf", "n/a", "1.33")
        assert (_fmt(math.inf, "tr"), _fmt(None, "tr")) == ("+inf", TR["term.na"])


class TestTurkishSpecialValues:
    """Turkish has one spelling per special value in every formatter."""

    def test_infinity(self) -> None:
        for fmt in (lambda x: fmt_spec(x, ".3g", "tr"), lambda x: fmt_num(x, 2, "tr")):
            assert fmt(math.inf) == "+inf"
            assert fmt(-math.inf) == "-inf"
        assert fmt_pct(math.inf, 0, "tr") == "%+inf"
        assert fmt_pct(1e307, 0, "tr") == "%+inf"   # x * 100 overflows

    def test_nan_and_none(self) -> None:
        na = TR["term.na"]
        assert fmt_spec(math.nan, ".3g", "tr") == "nan"
        assert fmt_num(math.nan, 2, "tr") == "nan"
        assert (fmt_spec(None, ".3g", "tr"), fmt_num(None, 2, "tr"), fmt_pct(None, 0, "tr")) == (na, na, na)

    def test_no_negative_zero(self) -> None:
        assert fmt_pct(-0.001, 0, "tr") == "%0"
        assert fmt_num(-0.0001, 2, "tr") == "0,00"
        assert fmt_spec(-0.0001, ".2f", "tr") == "0,00"
        assert fmt_spec(-0.0001, ".3g", "tr") == "-0,0001"   # a real negative keeps its sign
        assert fmt_pct(-0.25, 0, "tr") == "%-25"

    @pytest.mark.parametrize("spec", [",.2f", ",", ".0%", "%"])
    def test_ambiguous_specs_are_refused(self, spec: str) -> None:
        with pytest.raises(ValueError):
            fmt_spec(1234.5, spec, "tr")
        with pytest.raises(ValueError):
            fmt_spec(1234.5, spec, "en")


class TestPercent:
    def test_fmt_pct(self) -> None:
        assert fmt_pct(0.15) == "15%"
        assert fmt_pct(0.15, 0, "tr") == "%15"
        assert fmt_pct(0.955, 1, "tr") == "%95,5"
        assert fmt_pct(0.95, 0, "en") == "95%"

    @pytest.mark.parametrize("x", [0.05, 0.1, 0.55, 0.8222, 0.95, 0.24537])
    def test_fmt_pct_matches_the_old_arithmetic(self, x: float) -> None:
        assert fmt_pct(x, 0) == f"{x * 100:.0f}%"
        assert fmt_pct(1 - x, 0) == f"{100 * (1 - x):.0f}%"


# ---------------------------------------------------------------------------
# Placeholder roles: a number sits next to its own label in both languages
# ---------------------------------------------------------------------------
_INDEX_LABEL = re.compile(r"\b(Cpk|Cp|Ppk|Pp)\b")

#: Placeholder -> regex the text right before it (since the previous
#: placeholder) must end with, per language. Index placeholders are handled by
#: the "last index name before it" rule instead.
_LEAD_IN = {
    "r1": {"en": r"r1 = $", "tr": r"r1 = $"},
    "bound": {"en": r"\+/-$", "tr": r"±$"},
    "min_n": {"en": r"\(< $", "tr": r"\(< $"},
}
_INDEX_PLACEHOLDERS = {"cp": "Cp", "cpk": "Cpk", "ppk": "Ppk", "pp": "Pp"}


def _segments(template: str) -> list[tuple[str, str]]:
    """(text since the previous placeholder, placeholder) for every placeholder, in order."""
    out, lead = [], ""
    for literal, field, _, _ in _FORMATTER.parse(template):
        lead += literal
        if field is not None:
            out.append((lead, field))
            lead = ""
    return out


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("key", sorted(EN))
def test_index_values_sit_next_to_their_label(key: str, lang: str) -> None:
    """``Cpk ({cp})`` or ``r1 = {bound}`` would put a true number under a wrong name."""
    template = (EN if lang == "en" else TR)[key]
    fields = [field for _, field in _segments(template)]
    for lead, field in _segments(template):
        if field in _INDEX_PLACEHOLDERS:
            labels = _INDEX_LABEL.findall(lead)
            assert labels and labels[-1] == _INDEX_PLACEHOLDERS[field], (key, lang, field, lead)
        elif field in _LEAD_IN:
            assert re.search(_LEAD_IN[field][lang], lead), (key, lang, field, lead)
    if "lower" in fields and "upper" in fields:
        assert fields.index("lower") < fields.index("upper"), (key, lang)


# ---------------------------------------------------------------------------
# Placeholder order: the Turkish sentence keeps the English order unless the
# Turkish word order needs another one, and then the order is written down.
# ---------------------------------------------------------------------------
#: Keys whose Turkish template orders the placeholders differently, with the order.
TURKISH_ORDER = {
    # "... (bağımsız, {n} ölçümlük bir seri için yaklaşık {conf} güven sınırı)"
    "concl.autocorrelated_observations.positive": ("r1", "bound", "n", "conf"),
    "concl.autocorrelated_observations.negative": ("r1", "bound", "n", "conf"),
    # "ilk {first} ölçüm içindeki {k} ölçümden ... {n} ölçümün tümüne"
    "analysis.warn.limits_baseline.reading": ("first", "k", "n"),
    "analysis.warn.limits_baseline.subgroup": ("first", "k", "n"),
    # "Toplam {total} karakteristikten {failed} tanesi analiz edilemedi"
    "cli.failed": ("total", "failed"),
}


def _order(template: str) -> tuple[str, ...]:
    out: list[str] = []
    for _, field in _segments(template):
        if field not in out:
            out.append(field)
    return tuple(out)


@pytest.mark.parametrize("key", sorted(EN))
def test_placeholder_order(key: str) -> None:
    """``{first}`` and ``{k}`` (or ``{width}`` and ``{band}``) swapped would still format."""
    expected = TURKISH_ORDER.get(key, _order(EN[key]))
    assert _order(TR[key]) == expected, (key, _order(TR[key]), expected)


def test_order_table_lists_only_real_differences() -> None:
    for key, order in TURKISH_ORDER.items():
        assert order != _order(EN[key]), key
        assert set(order) == set(_order(EN[key])), key


# ---------------------------------------------------------------------------
# Embedded fragments mean what they should (glossary)
# ---------------------------------------------------------------------------
#: The Turkish fragments whose meaning a format check cannot see: a category
#: or a side swapped for another would still be valid Turkish.
EXPECTED_FRAGMENTS = {
    "term.cat.inadequate": "yetersiz",
    "term.cat.marginal": "sınırda",
    "term.cat.capable": "yeterli",
    "term.cat.excellent": "mükemmel",
    "term.cat.undefined": "tanımsız",
    "term.side.upper": "yalnız üst spesifikasyon limiti (USL) verilmiş",
    "term.side.lower": "yalnız alt spesifikasyon limiti (LSL) verilmiş",
    "term.headline_stab.stable": "Proses kararlı",
    "term.headline_stab.not_assessed": "Proses kararlılığı değerlendirilmedi",
}


@pytest.mark.parametrize("key", sorted(EXPECTED_FRAGMENTS))
def test_fragment_meaning(key: str) -> None:
    assert TR[key] == EXPECTED_FRAGMENTS[key]


def test_every_category_side_and_stability_fragment_is_pinned() -> None:
    prefixes = ("term.cat.", "term.side.", "term.headline_stab.")
    assert {k for k in TR if k.startswith(prefixes)} == set(EXPECTED_FRAGMENTS)
