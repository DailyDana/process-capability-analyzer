"""Turkish interpretation: the same findings as English, in Turkish words.

Every golden scenario (and a few extra cases: excluded points, imported
limits, an unstable baseline, a negative index, trailing readings, errors) is
run twice, with ``lang="en"`` and ``lang="tr"``. The two runs must produce the
same codes in the same order with the same severities and evidence; every
Turkish text must come from the Turkish catalogue, carry the same numbers as
its English twin (decimal comma instead of point) and contain no English word.

Texts that the lower layers produce in English and that this task does not
translate are named explicitly below (``ENGLISH_PASS_THROUGH``); nothing else
may arrive in English.
"""

from __future__ import annotations

import re
import string
from dataclasses import replace
from typing import Callable

import numpy as np
import pandas as pd
import pytest

from app.i18n import catalog_en, catalog_tr
from app.services.analysis import AnalysisRequest, ChartKind, PhaseSummary, make_spec, run_analysis
from app.services.data_loader import build_subgroups
from app.services.study import CharacteristicSpec, StudyOptions, StudyStatus, run_study
from tests.golden_scenarios import SCENARIOS
from tests.test_i18n import BANNED_RE

TR = catalog_tr.CATALOG
EN = catalog_en.CATALOG
_FORMATTER = string.Formatter()


# ---------------------------------------------------------------------------
# Matching a text to the Turkish catalogue
# ---------------------------------------------------------------------------
def _template_regex(template: str) -> str:
    parts = []
    for literal, field, _, _ in _FORMATTER.parse(template):
        parts.append(re.escape(literal))
        if field is not None:
            parts.append("(.+?)")
    return "".join(parts)


#: Whole-sentence templates (fragments and the bare "{pos} ({reason})" item excluded:
#: they would match almost anything).
_SENTENCE_KEYS = [
    k for k in TR if not k.startswith("term.") and k not in ("phase.left_out_item", "phase.left_out")
]
_SENTENCES = {k: re.compile(_template_regex(TR[k]), re.DOTALL) for k in _SENTENCE_KEYS}
_DESCRIBE = re.compile(
    "(?:" + _template_regex(TR["phase.imported"]) + ")|(?:"
    + _template_regex(TR["phase.baseline"]) + "(?:" + _template_regex(TR["phase.left_out"]) + ")?)",
    re.DOTALL,
)


def _literal_length(key: str) -> int:
    return sum(len(literal) for literal, _, _, _ in _FORMATTER.parse(TR[key]))


def turkish_keys(text: str) -> set[str]:
    """Every Turkish catalogue key whose template matches the whole text."""
    keys = {k for k, rx in _SENTENCES.items() if rx.fullmatch(text)}
    assert keys, f"not a Turkish catalogue text: {text!r}"
    return keys


def turkish_key(text: str) -> str:
    """The most specific matching key (the template with the most fixed text).

    Identical templates (the Cpk and Ppk band sentences) tie; any of them is
    a correct answer, so the first in sorted order is returned.
    """
    keys = turkish_keys(text)
    return sorted(keys, key=lambda k: (-_literal_length(k), k))[0]


_NUMBER = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?(?:e[+-]?\d+)?|inf\b)")


def numbers(text: str) -> list[str]:
    """Every number in the text (signs dropped, decimal comma read as a point), sorted."""
    return sorted(m.replace(",", ".") for m in _NUMBER.findall(text))


def assert_turkish(text: str) -> None:
    assert not BANNED_RE.search(text), (BANNED_RE.findall(text), text)


# ---------------------------------------------------------------------------
# What each placeholder holds: the same value, in the same role, in both languages
# ---------------------------------------------------------------------------
def _named_regex(template: str) -> "re.Pattern[str]":
    """The template as a regex with one named group per placeholder (repeats back-referenced)."""
    parts, seen = [], set()
    for literal, field, _, _ in _FORMATTER.parse(template):
        parts.append(re.escape(literal))
        if field is not None:
            parts.append(f"(?P={field})" if field in seen else f"(?P<{field}>.+?)")
            seen.add(field)
    return re.compile("".join(parts), re.DOTALL)


_NAMED = {lang: {k: _named_regex(v) for k, v in cat.items()} for lang, cat in (("en", EN), ("tr", TR))}
_SIGNED = re.compile(r"(?<![\w.,])(-?\d+(?:[.,]\d+)?(?:e[+-]?\d+)?|[+-]?inf\b)")

#: English values of the embedded fragments that differ in Turkish (category
#: names, side names, ...): none of them may fill a placeholder of a Turkish text.
ENGLISH_FRAGMENTS = {EN[k] for k in EN if k.startswith("term.") and EN[k] != TR[k]}


def signed_numbers(text: str) -> list[str]:
    """The numbers of a text in order, with their sign, decimal comma read as a point.

    ``+inf`` and ``inf`` are the same number (English keeps Python's ``inf`` in
    some sentences, Turkish always writes the sign).
    """
    return [m.replace(",", ".").replace("+inf", "inf") for m in _SIGNED.findall(text)]


def assert_same_bindings(en_text: str, tr_text: str) -> None:
    """Both texts come from the same key and every placeholder carries the same numbers.

    The texts are matched against the key's English and Turkish templates with
    one named group per placeholder; the numbers captured for ``{cpk}`` in
    English must be those captured for ``{cpk}`` in Turkish (in order, with
    sign), whatever the word order of the Turkish sentence. A Turkish value may
    not be an English fragment (``excellent``, ``upper (USL only)``).
    """
    problems = []
    for key in sorted(turkish_keys(tr_text)):
        en_m = _NAMED["en"][key].fullmatch(en_text)
        tr_m = _NAMED["tr"][key].fullmatch(tr_text)
        if en_m is None or tr_m is None:
            problems.append((key, "template does not match"))
            continue
        en_vals, tr_vals = en_m.groupdict(), tr_m.groupdict()
        wrong = {
            name: (en_vals[name], tr_vals[name])
            for name in en_vals
            if signed_numbers(en_vals[name]) != signed_numbers(tr_vals[name])
        }
        leaked = {name: v for name, v in tr_vals.items() if v.strip() in ENGLISH_FRAGMENTS}
        if not wrong and not leaked:
            return
        problems.append((key, wrong, leaked))
    raise AssertionError(f"placeholders bound differently: {problems}\nEN: {en_text}\nTR: {tr_text}")


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------
def _with(name: str, **changes) -> Callable[[], AnalysisRequest]:
    return lambda: replace(SCENARIOS[name](), **changes)


def _imported(count: int) -> Callable[[], AnalysisRequest]:
    def make() -> AnalysisRequest:
        limits = run_analysis(SCENARIOS["pistonrings"]()).limits
        return replace(SCENARIOS["pistonrings_phase1"](), frozen_limits=replace(limits, n_baseline=count))
    return make


def _imported_imr() -> AnalysisRequest:
    request = SCENARIOS["small_sample"]()
    limits = run_analysis(request).limits
    return replace(SCENARIOS["autocorrelation_positive"](), frozen_limits=limits)


def _negative_index() -> AnalysisRequest:
    # Zero spread, every reading above the USL: Cpk = -inf, an ordinary (very low) index.
    spec = make_spec(usl=11.0, lsl=None)[0]
    return AnalysisRequest(values=(12.0,) * 40, chart_kind=ChartKind.XBAR_R, subgroup_size=5, spec=spec)


def _overflowing(chart: ChartKind, **spec) -> Callable[[], AnalysisRequest]:
    """A stable series and a limit so far away that Cpk overflows to +inf (sigma > 0)."""
    def make() -> AnalysisRequest:
        values = tuple(round(float(v), 4) for v in np.random.RandomState(6).normal(10.0, 0.1, 60))
        return AnalysisRequest(
            values=values, chart_kind=chart, subgroup_size=1 if chart is ChartKind.IMR else 5,
            spec=make_spec(**spec)[0],
        )
    return make


EXTRA: dict[str, Callable[[], AnalysisRequest]] = {
    "overflow_usl_imr": _overflowing(ChartKind.IMR, usl=1e308, lsl=None),
    "overflow_lsl_xbar": _overflowing(ChartKind.XBAR_R, usl=None, lsl=-1e308),
    "overflow_both_xbar": _overflowing(ChartKind.XBAR_R, usl=1e308, lsl=-1e308),
    "baseline_excluded": _with(
        "pistonrings", excluded=((3, "T-12"), (7, "  ")),
    ),
    "imr_baseline_excluded": _with(
        "sample_measurements", n_baseline=30, excluded=((4, ""), (9, "M-04")),
    ),
    "baseline_unstable": _with("process_unstable", n_baseline=10),
    "imr_baseline_unstable": _with("small_sample", values=SCENARIOS["process_unstable"]().values[:40],
                                   original_indices=None, n_baseline=35),
    "imported_with_count": _imported(25),
    "imported_without_count": _imported(0),
    "imported_imr": _imported_imr,
    "negative_index": _negative_index,
    "trailing_readings": _with(
        "process_stable",
        values=SCENARIOS["process_stable"]().values[:58],
        original_indices=None,
    ),
}

CASES: dict[str, Callable[[], AnalysisRequest]] = {**SCENARIOS, **EXTRA}


def english_pass_through(request: AnalysisRequest) -> set[str]:
    """Texts this task leaves in English: the subgrouping note of ``build_subgroups``."""
    if request.chart_kind is ChartKind.IMR:
        return set()
    warning = build_subgroups(np.asarray(request.values, dtype=float), request.subgroup_size).warning
    return {warning} if warning else set()


@pytest.fixture(scope="module")
def runs() -> dict[str, tuple[AnalysisRequest, object, object]]:
    out = {}
    for name, make in CASES.items():
        request = make()
        out[name] = (
            request,
            run_analysis(replace(request, lang="en")),
            run_analysis(replace(request, lang="tr")),
        )
    return out


def _structure(interp) -> object:
    if interp is None:
        return None
    return (
        [(c.code, c.topic, c.severity, repr(c.evidence)) for c in interp.conclusions],
        [(r.code, r.category, r.severity, r.trigger_code) for r in interp.recommendations],
    )


def _pairs(en, tr) -> list[tuple[str, str]]:
    """(English, Turkish) text pairs of an outcome, aligned by position."""
    pairs = [(en.error, tr.error)] if en.error or tr.error else []
    pairs += list(zip(en.warnings, tr.warnings))
    if en.interpretation is not None:
        pairs.append((en.interpretation.headline, tr.interpretation.headline))
        pairs += [(a.text, b.text) for a, b in zip(en.interpretation.conclusions, tr.interpretation.conclusions)]
        pairs += [(a.text, b.text) for a, b in zip(en.interpretation.recommendations, tr.interpretation.recommendations)]
    return pairs


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestSameFindings:
    def test_every_case_runs(self, runs) -> None:
        for name, (_, en, tr) in runs.items():
            assert en.ok and tr.ok, (name, en.error, tr.error)

    @pytest.mark.parametrize("name", sorted(CASES))
    def test_same_codes_order_and_severities(self, runs, name: str) -> None:
        _, en, tr = runs[name]
        assert _structure(tr.interpretation) == _structure(en.interpretation)
        assert len(tr.warnings) == len(en.warnings)
        assert tr.ok == en.ok

    @pytest.mark.parametrize("name", sorted(CASES))
    def test_numbers_do_not_change(self, runs, name: str) -> None:
        _, en, tr = runs[name]
        if en.capability is None:
            assert tr.capability is None
        else:
            assert repr(tr.capability.as_dict()) == repr(en.capability.as_dict())
        assert repr(tr.descriptive.as_dict()) == repr(en.descriptive.as_dict())
        assert tr.limits == en.limits


class TestTurkishTexts:
    @pytest.mark.parametrize("name", sorted(CASES))
    def test_texts_come_from_the_turkish_catalogue(self, runs, name: str) -> None:
        request, en, tr = runs[name]
        allowed = english_pass_through(request)
        for en_text, tr_text in _pairs(en, tr):
            if tr_text in allowed:
                assert tr_text == en_text
                continue
            turkish_key(tr_text)

    @pytest.mark.parametrize("name", sorted(CASES))
    def test_same_numbers_as_english(self, runs, name: str) -> None:
        _, en, tr = runs[name]
        request = runs[name][0]
        allowed = english_pass_through(request)
        for en_text, tr_text in _pairs(en, tr):
            assert numbers(tr_text) == numbers(en_text), (en_text, tr_text)
            if tr_text not in allowed:
                assert_same_bindings(en_text, tr_text)

    @pytest.mark.parametrize("name", sorted(CASES))
    def test_no_english_words(self, runs, name: str) -> None:
        request, en, tr = runs[name]
        allowed = english_pass_through(request)
        for _, tr_text in _pairs(en, tr):
            if tr_text not in allowed:
                assert_turkish(tr_text)
        if tr.phase is not None and tr.phase.describe("tr") is not None:
            assert_turkish(tr.phase.describe("tr"))

    def test_decimal_comma(self, runs) -> None:
        _, en, tr = runs["process_stable"]
        assert "Cpk = 1.75" in en.interpretation.headline
        assert "Cpk = 1,75" in tr.interpretation.headline
        assert "[1,42; 2,08]" in tr.interpretation.conclusions[-1].text
        assert "%95" in tr.interpretation.conclusions[-1].text

    def test_pass_through_is_really_exercised(self, runs) -> None:
        request, en, tr = runs["trailing_readings"]
        assert english_pass_through(request) & set(tr.warnings)

    def test_every_branch_is_covered(self, runs) -> None:
        """The cases reach every engine and service sentence (and both sides of each variant)."""
        produced: set[str] = set()
        for request, en, tr in runs.values():
            allowed = english_pass_through(request)
            for _, tr_text in _pairs(en, tr):
                if tr_text not in allowed:
                    produced |= turkish_keys(tr_text)
        expected = {
            k for k in _SENTENCE_KEYS
            if k.startswith(("headline.", "concl.", "rec.", "analysis.warn."))
        }
        missing = expected - produced
        assert missing == NOT_REACHED_BY_SCENARIOS, sorted(missing)


#: Sentences no scenario reaches through ``run_analysis`` (covered elsewhere).
NOT_REACHED_BY_SCENARIOS: set[str] = set()


class TestFragmentChoice:
    """The engine picks the right fragment: the USL-only case names the upper side."""

    @pytest.mark.parametrize("name,side", [("one_sided_spec", "upper"), ("one_sided_lsl", "lower")])
    def test_side(self, runs, name: str, side: str) -> None:
        other = "lower" if side == "upper" else "upper"
        for lang, outcome, catalog in (("en", runs[name][1], EN), ("tr", runs[name][2], TR)):
            text = next(c.text for c in outcome.interpretation.conclusions if c.code == "one_sided_spec")
            assert catalog[f"term.side.{side}"] in text, (lang, text)
            assert catalog[f"term.side.{other}"] not in text, (lang, text)

    @pytest.mark.parametrize("name,category", [
        ("process_stable", "excellent"), ("one_sided_lsl", "capable"),
        ("off_center", "inadequate"), ("within_capability_not_assessed", None),
    ])
    def test_headline_category(self, runs, name: str, category) -> None:
        tr = runs[name][2].interpretation.headline
        for cat in ("inadequate", "marginal", "capable", "excellent", "undefined"):
            assert (f"({TR['term.cat.' + cat]})" in tr) == (cat == category), (cat, tr)


class TestOverflowingIndex:
    """Cpk = +inf without zero variation: English keeps its old ``inf`` in the headline."""

    def test_headline(self, runs) -> None:
        _, en, tr = runs["overflow_usl_imr"]
        assert en.interpretation.headline == "Process stable; Cpk = inf (excellent) on the evaluated data."
        assert tr.interpretation.headline == "Proses kararlı; değerlendirilen verilerde Cpk = +inf (mükemmel)."


class TestPhaseDescription:
    @pytest.mark.parametrize("summary", [
        PhaseSummary("imported", 40, 0, (), 0, 3),
        PhaseSummary("baseline", 40, 25, (), 1, 2),
        PhaseSummary("baseline", 40, 23, ((3, "T-12"), (8, " ")), 0, 2),
    ])
    def test_turkish_describe(self, summary: PhaseSummary) -> None:
        en, tr = summary.describe(), summary.describe("tr")
        assert _DESCRIBE.fullmatch(tr), tr
        assert_turkish(tr)
        assert numbers(tr) == numbers(en)

    def test_default_has_no_line(self) -> None:
        assert PhaseSummary("all", 10, 10, (), 0, 0).describe("tr") is None


class TestErrors:
    @pytest.mark.parametrize("values", [(), (1.0,), (1.0, float("nan"), 2.0)])
    def test_analysis_errors(self, values) -> None:
        request = AnalysisRequest(values=values, chart_kind=ChartKind.IMR)
        en, tr = run_analysis(request), run_analysis(replace(request, lang="tr"))
        assert not en.ok and not tr.ok
        assert turkish_key(tr.error).startswith("analysis.err.")
        assert numbers(tr.error) == numbers(en.error)
        assert_turkish(tr.error)

    def test_unknown_language_is_refused(self) -> None:
        with pytest.raises(ValueError):
            run_analysis(replace(SCENARIOS["process_stable"](), lang="de"))
        with pytest.raises(ValueError):
            run_study(pd.DataFrame({"A": [1.0, 2.0]}), [], StudyOptions(lang="de"))


class TestEnglishDefault:
    @pytest.mark.parametrize("name", sorted(CASES))
    def test_explicit_english_equals_the_default(self, runs, name: str) -> None:
        request, en, _ = runs[name]
        default = run_analysis(request)
        assert _pairs(default, default) == _pairs(en, en)


# ---------------------------------------------------------------------------
# The study service
# ---------------------------------------------------------------------------
def _study_frame() -> pd.DataFrame:
    rng = np.random.RandomState(5)
    base = [round(float(v), 4) for v in rng.normal(10.0, 0.3, 120)]
    frame = pd.DataFrame({
        "A": base[:60],
        "B": base[60:120],
        "Dup": base[:60],
        "Gappy": [v if k % 3 else None for k, v in enumerate(base[:60])],
        "Flat": [10.0] * 60,
    })
    return pd.concat([frame, frame[["Dup"]]], axis=1)


STUDY_SPECS = [
    CharacteristicSpec("A", lsl=8.5, usl=11.5),
    CharacteristicSpec("A", lsl=8.5, usl=11.5),                        # duplicate characteristic
    CharacteristicSpec("B"),                                           # no limits
    CharacteristicSpec("B2", lsl="abc", usl=11.5, nominal=True),       # not numbers
    CharacteristicSpec("C", lsl=8.5, usl=11.5, chart="zz"),            # unknown chart
    CharacteristicSpec("D", lsl=8.5, usl=11.5, subgroup_size=2.5),     # bad size
    CharacteristicSpec("E", lsl=8.5, usl=11.5, subgroup_size=3, chart=ChartKind.IMR),
    CharacteristicSpec("F", lsl=8.5, usl=11.5, subgroup_size=1, chart=ChartKind.XBAR_R),
    CharacteristicSpec("G", lsl=12.0, usl=11.0),                       # make_spec rejects it (English)
    CharacteristicSpec("Missing", lsl=8.5, usl=11.5),
    CharacteristicSpec("Dup", lsl=8.5, usl=11.5),
    CharacteristicSpec("Gappy", lsl=8.5, usl=11.5, subgroup_size=3),
    CharacteristicSpec("H", lsl=8.5, usl=11.5, error="Row 9: loader problem."),  # loader text (English)
    CharacteristicSpec("Flat", lsl=8.5, usl=11.5),
]
#: Characteristics whose reason comes from a layer this task does not translate.
STUDY_ENGLISH = {"G", "H"}


@pytest.fixture(scope="module")
def studies():
    frame = _study_frame()
    return (
        run_study(frame, STUDY_SPECS, StudyOptions()),
        run_study(frame, STUDY_SPECS, StudyOptions(lang="tr")),
    )


class TestStudy:
    def test_language_is_carried(self, studies) -> None:
        en, tr = studies
        assert en.lang == "en" and tr.lang == "tr"
        requests = [r.request for r in tr.results if r.request is not None]
        assert requests and all(req.lang == "tr" for req in requests)

    def test_same_statuses_and_ranking(self, studies) -> None:
        en, tr = studies
        assert [r.status for r in tr.results] == [r.status for r in en.results]
        assert [r.governing_index for r in tr.results] == [r.governing_index for r in en.results]
        assert tr.ranked == en.ranked
        assert StudyStatus.FAILED in {r.status for r in tr.results}

    def test_reasons_are_turkish(self, studies) -> None:
        en, tr = studies
        for a, b in zip(en.results, tr.results):
            if a.status is not StudyStatus.FAILED:
                continue
            if a.spec.name in STUDY_ENGLISH:
                assert b.outcome.error == a.outcome.error
                continue
            key = turkish_key(b.outcome.error)
            assert key.startswith(("study.err.", "analysis.err.")), (a.spec.name, key)
            assert numbers(b.outcome.error) == numbers(a.outcome.error)
            assert_same_bindings(a.outcome.error, b.outcome.error)
            assert_turkish(b.outcome.error)

    def test_every_study_reason_is_covered(self, studies) -> None:
        _, tr = studies
        keys = {
            turkish_key(r.outcome.error) for r in tr.results
            if r.status is StudyStatus.FAILED and r.spec.name not in STUDY_ENGLISH
        }
        assert keys == {
            "study.err.duplicate", "study.err.no_limits", "study.err.not_a_number",
            "study.err.unknown_chart", "study.err.subgroup_size", "study.err.imr_subgroup",
            "study.err.xbar_subgroup", "study.err.column_missing", "study.err.column_duplicate",
            "study.err.no_complete_subgroup",
        }

    def test_both_numbers_named_in_one_reason(self, studies) -> None:
        _, tr = studies
        reason = next(r.outcome.error for r in tr.results if r.spec.name == "B2")
        marker = TR["study.err.not_a_number"].split("{label}")[1].split("{value}")[0]
        assert reason.count(marker) == 2

    def test_study_level_errors(self) -> None:
        frame = _study_frame()
        for specs in ([], [CharacteristicSpec("Missing", lsl=1.0, usl=2.0)]):
            en = run_study(frame, specs)
            tr = run_study(frame, specs, StudyOptions(lang="tr"))
            assert not en.ok and not tr.ok
            assert turkish_key(tr.error).startswith("study.err.")
            assert numbers(tr.error) == numbers(en.error)
            assert_turkish(tr.error)

    def test_texts_of_analysed_characteristics_are_turkish(self, studies) -> None:
        en, tr = studies
        for a, b in zip(en.results, tr.results):
            if not b.outcome.ok:
                continue
            allowed = english_pass_through(b.request)
            for en_text, tr_text in _pairs(a.outcome, b.outcome):
                if tr_text in allowed:
                    continue
                turkish_key(tr_text)
                assert numbers(tr_text) == numbers(en_text)
                assert_turkish(tr_text)
