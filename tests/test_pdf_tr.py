"""Turkish PDF reports and the Turkish command line (Task 8).

The English reports are frozen by the golden story files (``test_golden_en.py``)
and must not change; these tests check the Turkish side:

* no English left in the Turkish report text (the calculations appendix and
  the bibliography, which stay in their own language, are cut out
  explicitly), and the Turkish words of the glossary are there;
* the same numbers in both languages (Cp, Cpk, Pp, Ppk, warnings, notes);
* the free texts of the calculation layers (``src.*``, ``warn.*``) are all
  recognised, so none of them is left in English;
* the study report and the command line with ``--lang tr``;
* untrusted text stays text inside the catalogue's sentences.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import re
import string
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.lib.units import mm

from app.capability.guards import Severity as GuardSeverity
from app.charts import render as chart_render
from app.cli import EXIT_PARTIAL, main
from app.data.models import DataRegime
from app.data.validation import clean_numeric_detailed
from app.i18n import catalog_en, catalog_tr, has_key, t
from app.i18n.source_text import SOURCE_KEYS, localize_source_text, match_english
from app.interpret.models import ConclusionTopic, Severity
from app.reporting import pdf_report, study_pdf
from app.reporting.fonts import FONT_BOLD, FONT_REGULAR, register_fonts
from app.reporting.study_pdf import StudyMeta, build_study_pdf_bytes, summary_rows, summary_table
from app.services.analysis import run_analysis
from app.services.study import CharacteristicSpec, StudyOptions, StudyStatus, run_study
from app.services.study_loader import load_study
from app.spc.limits import ChartType
from app.spc.rules import NELSON_RULES, WESTERN_ELECTRIC_RULES, Direction, RuleSet
from app.statistics.variation import WithinEstimator
from tests.golden_scenarios import CASES, PDF_SCENARIOS, pdf_bytes, pdf_text, scenario, story_text

ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "examples" / "study_shaft.xlsx"

#: English words that must not appear (as words, any case) in Turkish report text:
#: Task 7's list, its category names, and the words the Task 8 brief names.
#: ``not`` is not on it: it is a Turkish word ("Not:").
RESIDUE_WORDS = (
    "the", "is", "are", "of", "and", "with", "from", "for", "does", "this", "that",
    "process", "stable", "unstable", "capable", "subgroup", "reading", "upper",
    "lower", "only", "rules",
    "inadequate", "marginal", "excellent", "undefined",
    "conclusion", "recommendation", "page",
)
RESIDUE_RE = re.compile(r"\b(" + "|".join(RESIDUE_WORDS) + r")\b", re.IGNORECASE)

#: Glossary terms (design document) that a Turkish single report must use.
GLOSSARY_TERMS = (
    "kontrol grafiği", "kontrol limiti", "merkez çizgisi", "spesifikasyon", "alt grup",
    "ortalama", "standart sapma", "aralık", "kararlı", "kararsız", "kural ihlali",
    "yeterlilik", "normallik", "güven aralığı", "gözlem", "istatistiksel tespitler",
    "mühendislik önerileri", "yöntem", "tanımlayıcı istatistikler", "ek", "sigma seviyesi",
    "özel neden",
)


def _lower_tr(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _cut_kept_english(text: str) -> str:
    """The Turkish report text without the parts that stay in their own language.

    The bibliography (from its lead-in to the end of the paragraph) and the
    calculations appendix (its rows are the derivation layer's English).
    """
    lead = t("pdf.app.references", "tr")
    while lead in text:
        start = text.index(lead)
        end = text.find("1990.", start)
        assert end != -1, "the bibliography ends with Bissell 1990"
        text = text[:start] + text[end + len("1990."):]
    heading = t("pdf.calc.h", "tr")
    if heading in text:
        text = text[: text.index(heading)]
    return text


def _residue(text: str) -> list[str]:
    return sorted({m.group(0) for m in RESIDUE_RE.finditer(text)})


#: Catalogue values that are the same in both languages by design (test_i18n.py).
_SAME_BY_DESIGN = {"term.limit.lsl", "term.limit.usl", "term.limit.nominal", "term.chart.imr",
                   "phase.left_out_item", "warn.detail"}


def _english_pieces() -> set[str]:
    """The fixed English texts of the catalogue that a Turkish report must not contain.

    Whole values of five characters or more, and the fixed pieces (12
    characters or more) of templates with placeholders; markup removed.
    Identifiers such as ``one_sided_spec`` are left out: they are also the
    codes the Code columns show in every language.
    """
    pieces = set()
    for key, en in catalog_en.CATALOG.items():
        if key in _SAME_BY_DESIGN:
            continue
        literals = [lit for lit, _, _, _ in string.Formatter().parse(en)]
        if len(literals) == 1 and len(en) >= 5:
            pieces.add(en)
        else:
            pieces.update(lit.strip() for lit in literals if len(lit.strip()) >= 12)
    pieces = {re.sub(r"<[^>]+>", "", p).replace("&amp;", "&").replace("&lt;", "<") for p in pieces}
    return {p for p in pieces if not re.fullmatch(r"[a-z0-9_]+", p)}


def _english_catalogue_text(text: str) -> list[str]:
    return sorted(p for p in _english_pieces()
                  if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", text))


def _tr(name: str):
    request, cleaning = scenario(name)
    return dataclasses.replace(request, lang="tr"), cleaning


def _en(name: str):
    return scenario(name)


def _story(name: str, lang: str) -> list[str]:
    request, cleaning = _tr(name) if lang == "tr" else _en(name)
    return story_text(run_analysis(request), request, cleaning=cleaning, lang=lang)


def _single_pdf(outcome, request, cleaning, lang: str) -> bytes:
    return pdf_bytes(outcome, request, cleaning=cleaning, lang=lang)


def _swap(text: str) -> str:
    """Turkish number marks back to English (``1.234,5`` -> ``1,234.5``)."""
    return text.translate({ord(","): ".", ord("."): ","})


#: Scenarios that make a PDF (they have a specification).
REPORT_SCENARIOS = tuple(
    name for name in CASES
    if not name.startswith("no_spec")
)


@pytest.fixture(scope="module")
def stories() -> dict[tuple[str, str], list[str]]:
    return {(name, lang): _story(name, lang) for name in REPORT_SCENARIOS for lang in ("en", "tr")}


# ---------------------------------------------------------------------------
# (a), (b) Single-characteristic report
# ---------------------------------------------------------------------------
class TestSingleReport:
    @pytest.mark.parametrize("name", PDF_SCENARIOS)
    def test_no_english_left(self, name: str) -> None:
        request, cleaning = _tr(name)
        text = pdf_text(run_analysis(request), request, cleaning=cleaning, lang="tr")
        kept = _cut_kept_english(text)
        assert len(kept) > 0.5 * len(text)       # the cut took only the appendices
        assert _residue(kept) == []

    @pytest.mark.parametrize("name", REPORT_SCENARIOS)
    def test_no_english_left_in_any_story(self, name: str, stories) -> None:
        text = _cut_kept_english("\n".join(stories[(name, "tr")]))
        # Characteristic and meta texts of the corpus are data, not report text.
        assert _residue(text) == [], name

    def test_no_english_catalogue_text_left(self, stories) -> None:
        """No fixed English text of the catalogue in any Turkish story (beyond the word list)."""
        for name in REPORT_SCENARIOS:
            text = _cut_kept_english("\n".join(stories[(name, "tr")]))
            for data in ("Operator A", "Golden corpus scenario", "Inside diameter"):
                text = text.replace(data, "")   # the corpus' meta values are data, not report text
            assert _english_catalogue_text(text) == [], name

    @pytest.mark.parametrize("name", PDF_SCENARIOS)
    def test_turkish_words_are_there(self, name: str) -> None:
        request, cleaning = _tr(name)
        text = _lower_tr(pdf_text(run_analysis(request), request, cleaning=cleaning, lang="tr"))
        assert "tespit" in text and "öneri" in text
        found = [term for term in GLOSSARY_TERMS if term in text]
        assert len(found) >= 10, found

    def test_headings_are_from_the_catalogue(self, stories) -> None:
        lines = stories[("pistonrings", "tr")]
        for key in ("pdf.meth.h", "pdf.desc.h", "pdf.spc.h", "pdf.cap.h", "pdf.concl.h",
                    "pdf.rec.h", "pdf.app.h", "pdf.calc.h", "pdf.cover.title"):
            assert t(key, "tr") in lines, key

    def test_calculations_appendix_says_it_is_english(self, stories) -> None:
        lines = stories[("pistonrings", "tr")]
        start = lines.index(t("pdf.calc.h", "tr"))
        assert lines[start + 1] == t("pdf.calc.intro", "tr", digits=6)
        assert "Hesap adımları İngilizce gösterilmiştir" in lines[start + 1]   # the brief's note


# ---------------------------------------------------------------------------
# (c) The same numbers in both languages
# ---------------------------------------------------------------------------
_INDEX_ROW = re.compile(r"^(Cp|Cpk|Cpu|Cpl|Pp|Ppk|Ppu|Ppl|USL|LSL|N) \| (.+)$")


class TestSameNumbers:
    @pytest.mark.parametrize("name", REPORT_SCENARIOS)
    def test_index_rows_are_equal(self, name: str, stories) -> None:
        def rows(lines, lang, swap):
            body = lines[: lines.index(t("pdf.app.h", lang))]    # the report, not its appendices
            return [(m.group(1), swap(m.group(2))) for m in map(_INDEX_ROW.match, body) if m]

        en = rows(stories[(name, "en")], "en", lambda s: s)
        tr = rows(stories[(name, "tr")], "tr", lambda s: _swap(s).replace("—", "n/a"))
        assert en and en == tr

    @pytest.mark.parametrize("name", REPORT_SCENARIOS)
    def test_every_number_of_the_report_body_is_in_both(self, name: str, stories) -> None:
        """Numbers of the tables, warnings and notes: the same multiset in both languages.

        Taken from the sections before the appendices; the violation
        explanations are cut (Turkish shows the rule's fixed definition by rule
        ID, English the rule layer's sentence with positions).
        """
        def numbers(lines, lang):
            body = []
            for line in lines:
                if line in (t("pdf.app.h", lang),):
                    break
                if line.startswith(("N1 |", "N2 |", "N3 |", "N4 |", "N5 |", "N6 |", "N7 |", "N8 |",
                                    "WE1 |", "WE2 |", "WE3 |", "WE4 |")):
                    line = line.split(" | ")[4]   # the affected observations only
                body.append(line)
            # A long cell is clipped with a mark that counts the characters left
            # out; the two languages' sentences differ in length, so it is cut.
            text = re.sub(r" … \[(truncated|kısaltıldı), [\d.,]+ [^\]]*\]", "", "\n".join(body))
            if lang == "tr":
                text = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", text)     # 1.699,9 -> 1699,9
                text = re.sub(r"(?<=\d),(?=\d)", ".", text)          # 1699,9 -> 1699.9
                text = text.replace("%", " ")
            else:
                text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
                text = text.replace("%", " ")
            return sorted(re.findall(r"\d+(?:\.\d+)?(?:e[+-]\d+)?", text))

        en = numbers(stories[(name, "en")], "en")
        tr = numbers(stories[(name, "tr")], "tr")
        # English "sections 5-6" is Turkish "5. ve 6. bölümlerdedir": the same digits.
        assert en == tr, (name, sorted(set(en) ^ set(tr)))

    @pytest.mark.parametrize("name", REPORT_SCENARIOS)
    def test_same_count_of_warnings_and_notes(self, name: str, stories) -> None:
        def count(lines):
            return (sum(1 for ln in lines if ln.startswith("• ")),
                    sum(1 for ln in lines if re.match(r"^\[[A-ZİÜĞŞÇÖ]+\] ", ln)))

        assert count(stories[(name, "en")]) == count(stories[(name, "tr")])


# ---------------------------------------------------------------------------
# Free texts of the calculation layers
# ---------------------------------------------------------------------------
def _source_texts(outcome) -> list[tuple[str, str]]:
    cap = outcome.capability
    out: list[tuple[str, str]] = []
    if cap is None:
        return out
    if cap.cpk_ci is not None:
        out += [("caveat", c) for c in cap.cpk_ci.caveats]
    out += [(f"warn.{w.code}", w.message) for w in cap.warnings]
    if cap.normality is not None and cap.normality.note:
        out.append(("normality", cap.normality.note))
    return out


def _forced_outcomes():
    """Analyses that reach the rarer texts: n < 3, zero variance, rejection, small N, unordered."""
    from app.services.analysis import AnalysisRequest, ChartKind, make_spec

    spec, _, _ = make_spec(usl=12.0, lsl=8.0, nominal=10.0, unit="mm")
    rng = np.random.RandomState(9)
    cases = [
        AnalysisRequest(values=(10.0, 10.2), chart_kind=ChartKind.IMR, subgroup_size=1, spec=spec),
        AnalysisRequest(values=(10.0,) * 8, chart_kind=ChartKind.IMR, subgroup_size=1, spec=spec),
        AnalysisRequest(values=tuple(rng.normal(10, 0.3, 12)), chart_kind=ChartKind.IMR,
                        subgroup_size=1, spec=spec),
        AnalysisRequest(values=tuple(10 + 3 * rng.uniform(0, 1, 120) ** 4), chart_kind=ChartKind.XBAR_R,
                        subgroup_size=5, spec=spec),
        AnalysisRequest(values=tuple(rng.normal(10, 0.3, 40)), chart_kind=ChartKind.XBAR_R,
                        subgroup_size=5, spec=spec, time_ordered=False),
    ]
    return cases


class TestSourceTexts:
    def test_every_source_text_is_recognised(self) -> None:
        requests = [scenario(name)[0] for name in CASES] + _forced_outcomes()
        texts = []
        for request in requests:
            texts += _source_texts(run_analysis(request))
        unknown = [text for _, text in texts if not localize_source_text(text, "en")[1]]
        assert unknown == []
        # Every pattern is reached by a real text, except the scipy failure path.
        used = {key for key in SOURCE_KEYS for _, text in texts
                if match_english(key, text) is not None}
        assert set(SOURCE_KEYS) - used == {"src.norm.failed"}

    def test_warning_texts_match_their_own_code(self) -> None:
        requests = [scenario(name)[0] for name in CASES] + _forced_outcomes()
        for request in requests:
            for kind, text in _source_texts(run_analysis(request)):
                if kind.startswith("warn."):
                    assert match_english(kind, text) is not None, (kind, text)

    def test_turkish_keeps_the_numbers(self) -> None:
        requests = [scenario(name)[0] for name in CASES] + _forced_outcomes()
        for request in requests:
            for _, text in _source_texts(run_analysis(request)):
                tr, known = localize_source_text(text, "tr")
                assert known and tr != text
                en_numbers = re.findall(r"\d+(?:\.\d+)?(?:e[+-]\d+)?", text)
                tr_numbers = re.findall(r"\d+(?:,\d+)?(?:e[+-]\d+)?", tr)
                assert [n.replace(",", ".") for n in tr_numbers] == en_numbers, (text, tr)
                assert _residue(tr.replace("'Capability, non-normal'", "")) == [], tr

    def test_unknown_text_stays_as_it_is(self) -> None:
        assert localize_source_text("A brand new caveat.", "tr") == ("A brand new caveat.", False)
        assert localize_source_text("A brand new caveat.", "en") == ("A brand new caveat.", False)
        with pytest.raises(ValueError):
            localize_source_text("x", "de")

    def test_english_is_never_changed(self) -> None:
        for request in [scenario(name)[0] for name in CASES]:
            for _, text in _source_texts(run_analysis(request)):
                assert localize_source_text(text, "en") == (text, True)

    def test_unstable_detail_is_translated_piece_by_piece(self) -> None:
        en = t("warn.unstable_process", "en",
               detail=" (location chart: N1, N2; dispersion chart: N1)")
        tr, known = localize_source_text(en, "tr")
        detail = t("warn.detail", "tr", items="; ".join(
            (t("warn.detail.location", "tr", rules="N1, N2"),
             t("warn.detail.dispersion", "tr", rules="N1"))))
        assert known and tr == t("warn.unstable_process", "tr", detail=detail)
        odd = t("warn.unstable_process", "en", detail=" (something else: N1)")
        assert localize_source_text(odd, "tr") == (odd, False)


# ---------------------------------------------------------------------------
# Catalogue coverage of the lower layers' codes
# ---------------------------------------------------------------------------
class TestFix1:
    """Review round 1 of Task 8 (degisiklikler.md, "T8 (inceleme kararları)" 1-4)."""

    @staticmethod
    def _violation_rows(lines):
        return [ln for ln in lines if re.match(r"^(N[1-8]|WE[1-4]) \| ", ln)]

    def test_turkish_rule_rows_carry_value_limit_and_chart(self, stories) -> None:
        tr = self._violation_rows(stories[("process_unstable", "tr")])
        en = self._violation_rows(stories[("process_unstable", "en")])
        assert len(tr) == len(en) == 2
        assert tr[0] != tr[1]                       # the X-bar and the R row are told apart
        request, _ = scenario("process_unstable")
        models = run_analysis(request).chart_models
        for row, model in zip(tr, (models.location, models.dispersion)):
            explanation = row.split(" | ")[5]
            assert explanation.startswith(t(f"chart.title.{model.chart_type.value}", "tr"))
            point = next(p for p in model.points if p.beyond_limits)
            assert format(point.value, ".6g").replace(".", ",") in explanation
            assert format(model.ucl, ".6g").replace(".", ",") in explanation

    def test_english_rule_rows_are_the_rule_layers(self, stories) -> None:
        request, _ = scenario("process_unstable")
        outcome = run_analysis(request)
        texts = [row.split(" | ")[5] for row in self._violation_rows(stories[("process_unstable", "en")])]
        expected = [v.explanation for ev in (outcome.location_eval, outcome.dispersion_eval)
                    for v in ev.violations]
        assert texts == expected

    def test_turkish_rows_of_other_rules_name_the_chart(self) -> None:
        lines = _story("long_term_drift", "tr")
        rows = self._violation_rows(lines)
        assert rows
        titles = tuple(t(f"chart.title.{k}", "tr") for k in ("xbar_r", "r"))
        assert all(row.split(" | ")[5].startswith(titles) for row in rows)

    @pytest.mark.parametrize("key", sorted(k for k in catalog_en.CATALOG
                                          if k.split(".")[0] in ("concl", "rec", "headline", "warn",
                                                                 "src", "analysis", "rule", "study")))
    def test_turkish_texts_fit_a_table_cell(self, key: str) -> None:
        """Every Turkish text that can land in a table cell stays under the clipping limit,
        with typical values in its placeholders."""
        template = catalog_tr.CATALOG[key]
        fields = {f for _, f, _, _ in string.Formatter().parse(template) if f}
        text = t(key, "tr", **{f: "12,345" for f in fields})
        assert len(text) < pdf_report.CELL_TEXT_LIMIT, (key, len(text))

    def test_calculations_note_names_the_decimal_point(self) -> None:
        intro = t("pdf.calc.intro", "tr", digits=6)
        assert "ondalık ayırıcı noktadır" in intro

    def test_wording(self) -> None:
        assert "gerekmiyor" not in t("pdf.rec.none", "tr")
        for part in ("name", "text"):
            assert "1 sigma içinde" in t(f"rule.N7.{part}", "tr")
        assert t("topic.within_vs_overall", "tr") != "dönemler arası"
        assert "yaklaşıktır" not in t("src.ci.small_sample", "tr", n="12")
        assert "yaklaşıktır" not in t("src.ci.within_dof", "tr")


class TestCodesHaveTexts:
    def test_every_rule_has_a_name_and_a_definition(self) -> None:
        for rule in (*WESTERN_ELECTRIC_RULES, *NELSON_RULES):
            for part in ("name", "text"):
                assert has_key(f"rule.{rule.rule_id}.{part}"), rule.rule_id
            assert t(f"rule.{rule.rule_id}.name", "en") == rule.rule_name

    @pytest.mark.parametrize("prefix, enum", [
        ("topic", ConclusionTopic), ("severity", Severity), ("severity_upper", Severity),
        ("severity", GuardSeverity), ("direction", Direction), ("rule_set", RuleSet),
        ("regime", DataRegime), ("estimator", WithinEstimator), ("status", StudyStatus),
        ("chart.title", ChartType), ("chart.y", ChartType),
    ])
    def test_every_enum_value_has_a_text(self, prefix: str, enum) -> None:
        for member in enum:
            assert has_key(f"{prefix}.{member.value}"), (prefix, member)

    def test_english_enum_texts_are_the_values(self) -> None:
        for prefix, enum in (("topic", ConclusionTopic), ("severity", Severity),
                             ("direction", Direction), ("rule_set", RuleSet),
                             ("regime", DataRegime), ("estimator", WithinEstimator)):
            for member in enum:
                assert t(f"{prefix}.{member.value}", "en") == member.value
        for member in Severity:
            assert t(f"severity_upper.{member.value}", "en") == member.value.upper()
        assert study_pdf.STATUS_LABELS == {s.value: t(f"status.{s.value}", "en") for s in StudyStatus}

    def test_english_chart_texts_are_the_model_defaults(self) -> None:
        from app.charts import model as chart_model

        for kind in ChartType:
            assert t(f"chart.title.{kind.value}", "en") == chart_model._default_title_for(kind)
            assert t(f"chart.y.{kind.value}", "en") == chart_model._y_axis_label_for(kind, None)
            x_key = "chart.x.subgroup" if chart_model.x_axis_label_for(kind) == "Subgroup" \
                else "chart.x.observation"
            assert t(x_key, "en") == chart_model.x_axis_label_for(kind)

    def test_english_exclusion_reasons_are_the_cleaning_layer_texts(self) -> None:
        cleaning = clean_numeric_detailed(["", "abc", float("inf"), 1.0])
        reasons = {r.status.value: r.reason for r in cleaning.excluded}
        assert reasons["missing"] == t("note.reason.missing", "en")
        assert reasons["non_numeric"] == t("note.reason.non_numeric", "en", raw=repr("abc"))
        assert reasons["non_finite"] == t("note.reason.non_finite", "en")

    def test_turkish_exclusion_notes(self) -> None:
        request, cleaning = _tr("excluded_rows")
        lines = story_text(run_analysis(request), request, cleaning=cleaning, lang="tr")
        def note(row: int, reason: str) -> str:
            return "• " + t("note.row", "tr", row=row, reason=reason)

        expected = [
            note(3, t("note.reason.missing", "tr")),
            note(17, t("note.reason.non_numeric", "tr", raw=repr("abc"))),
            note(18, t("note.reason.non_finite", "tr")),
            note(41, t("note.reason.missing", "tr")),
        ]
        assert [ln for ln in lines if ln in expected] == expected


# ---------------------------------------------------------------------------
# Layout: fixed Turkish labels fit their columns
# ---------------------------------------------------------------------------
class TestLayout:
    def test_summary_header_and_status_names_fit(self) -> None:
        register_fonts()
        widths = study_pdf._SUMMARY_WIDTHS_MM["tr"]
        assert sum(widths) == sum(study_pdf._SUMMARY_WIDTHS_MM["en"])
        room = [w * mm - 2 * study_pdf._SUMMARY_PADDING for w in widths]
        header = study_pdf._summary_header("tr")
        for k, c in enumerate(study_pdf._SUMMARY_PDF_COLUMNS):
            assert stringWidth(header[c], FONT_BOLD, study_pdf._SUMMARY_FONT_SIZE) <= room[k], header[c]
        for status in StudyStatus:
            label = t(f"status.{status.value}", "tr")
            font = FONT_BOLD if status.value in study_pdf._STATUS_COLOURS else FONT_REGULAR
            assert stringWidth(label, font, study_pdf._SUMMARY_FONT_SIZE) <= room[10], label
        for key in ("pdf.study.yes", "pdf.study.no"):
            assert stringWidth(t(key, "tr"), FONT_REGULAR, study_pdf._SUMMARY_FONT_SIZE) <= room[5]

    def test_no_turkish_cell_overflows_where_english_does_not(self, shaft) -> None:
        """Plain (non-wrapping) table cells: every Turkish cell that is wider than its column
        or cut with "…" is also so in English (the calculations table's own cells), or is a
        name cut on purpose."""
        from unittest import mock
        from reportlab.platypus import SimpleDocTemplate, Table

        register_fonts()

        def tables(build) -> list:
            captured = []
            real = SimpleDocTemplate.build

            def capture(self, flowables, *args, **kwargs):
                captured.append(list(flowables))
                return real(self, flowables, *args, **kwargs)

            with mock.patch.object(SimpleDocTemplate, "build", capture):
                build()
            return [f for f in captured[0] if isinstance(f, Table)]

        def too_wide(found: list) -> set:
            out = set()
            for table in found:
                for r, row in enumerate(table._cellvalues):
                    for c, cell in enumerate(row):
                        if isinstance(cell, str) and cell:
                            style = table._cellStyles[r][c]
                            room = table._colWidths[c] - style.leftPadding - style.rightPadding
                            if (stringWidth(cell, style.fontname, style.fontsize) > room + 0.01
                                    or cell.endswith("…")):
                                out.add(cell)
            return out

        loaded, en_study, tr_study = shaft
        found = {}
        for lang, study in (("en", en_study), ("tr", tr_study)):
            cells = too_wide(tables(lambda: build_study_pdf_bytes(
                study, StudyMeta(title="x"), include_calculations=True)))
            for name in ("process_unstable", "pistonrings", "small_sample"):
                request, cleaning = _tr(name) if lang == "tr" else _en(name)
                outcome = run_analysis(request)
                cells |= too_wide(tables(lambda: _single_pdf(outcome, request, cleaning, lang)))
            found[lang] = cells
        names = {r.spec.name for r in tr_study.results}
        extra = {c for c in found["tr"] - found["en"]
                 if not (c.endswith("…") and any(n.startswith(c[:-1]) for n in names))}
        assert extra == set()

    def test_plain_table_cells_fit(self) -> None:
        register_fonts()
        room = {"topic": 26 * mm - 10, "severity": 16 * mm - 10}
        for topic in ConclusionTopic:
            label = t(f"topic.{topic.value}", "tr")
            assert stringWidth(label, FONT_REGULAR, 8) <= room["topic"], label
        for sev in Severity:
            assert stringWidth(t(f"severity.{sev.value}", "tr"), FONT_REGULAR, 8) <= room["severity"]
        for key, width in (("pdf.concl.severity", 16), ("pdf.rec.severity", 16),
                           ("pdf.viol.rule_id", 15), ("pdf.viol.direction", 19),
                           ("pdf.viol.rule_set", 27), ("pdf.concl.topic", 26)):
            assert stringWidth(t(key, "tr"), FONT_BOLD, 8) <= width * mm - 10, key


# ---------------------------------------------------------------------------
# (d) Study report
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def shaft():
    loaded = load_study(WORKBOOK.read_bytes(), WORKBOOK.name)
    assert loaded.ok, loaded.error
    en = run_study(loaded.frame, loaded.specs, StudyOptions(), source_name=WORKBOOK.name)
    tr = run_study(loaded.frame, loaded.specs, StudyOptions(lang="tr"), source_name=WORKBOOK.name)
    return loaded, en, tr


def _pdf_pages(data: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


class TestStudyReport:
    @pytest.mark.parametrize("calculations", [False, True])
    def test_no_english_left(self, shaft, calculations: bool) -> None:
        loaded, _, tr = shaft
        pages = _pdf_pages(build_study_pdf_bytes(
            tr, StudyMeta(title="Yeterlilik çalışması", part_id="SHAFT-001"),
            include_calculations=calculations, warnings=loaded.warnings))
        text = re.sub(r"\s+", " ", " ".join(pages))
        # Each calculations appendix starts on a new page and runs until the
        # next characteristic (whose page says "Durum:") or the technical
        # appendix: those pages are cut.
        kept, in_calc = [], False
        for page in pages:
            page = re.sub(r"\s+", " ", page)
            if t("pdf.calc.h", "tr") in page:
                in_calc = True
                kept.append(page[: page.index(t("pdf.calc.h", "tr"))])
                continue
            if in_calc and (t("pdf.study.status", "tr") in page or t("pdf.app.h", "tr") in page):
                in_calc = False
            if not in_calc:
                kept.append(page)
        assert (t("pdf.calc.h", "tr") in text) is calculations
        kept_text = _cut_kept_english(" ".join(kept))
        assert len(kept_text) > 0.5 * len(text)
        assert _residue(kept_text) == []

    def test_no_english_catalogue_text_in_study_reports(self, shaft) -> None:
        """The catalogue-text scan over study reports: the sample study and one that has
        every cover field, an unspecified column, a failed characteristic and loader notes."""
        from unittest import mock
        from reportlab.platypus import SimpleDocTemplate
        from tests.golden_scenarios import _flowable_lines

        def lines(build) -> str:
            captured = []
            real = SimpleDocTemplate.build

            def capture(self, flowables, *args, **kwargs):
                captured.append(list(flowables))
                return real(self, flowables, *args, **kwargs)

            with mock.patch.object(SimpleDocTemplate, "build", capture):
                build()
            return _cut_kept_english("\n".join(_flowable_lines(captured[0])))

        loaded, _, tr = shaft
        frame = pd.DataFrame({
            "çap": list(np.round(np.random.RandomState(3).normal(10, 0.3, 60), 4)),
            "fazla": [1.0] * 60,
            "düz": [10.0] * 60,
        })
        specs = (CharacteristicSpec("çap", lsl=9.0, usl=11.0, unit="mm"),
                 CharacteristicSpec("düz", lsl=9.0, usl=11.0),
                 CharacteristicSpec("yok", lsl=1.0, usl=2.0))
        forced = run_study(frame, specs, StudyOptions(lang="tr"), source_name="ölçüm.csv")
        meta = StudyMeta(title="Çalışma", part_id="P-1", customer="Müşteri A", prepared_by="Kalite",
                         notes="İlk numune.")
        texts = [
            lines(lambda: build_study_pdf_bytes(tr, include_calculations=True)),
            lines(lambda: build_study_pdf_bytes(forced, meta, warnings=("okuma notu",))),
        ]
        for text in texts:
            assert _english_catalogue_text(text) == []
            assert _residue(text) == []

    def test_summary_shows_the_turkish_status_names(self, shaft) -> None:
        _, _, tr = shaft
        first = _pdf_pages(build_study_pdf_bytes(tr, StudyMeta(title="Ç")))[0]
        for name in ("Yeterli", "Sınırda", "Yetersiz", "Kararsız", "Analiz edilemedi"):
            assert name in first
        header, rows = summary_table(tr, "tr")
        assert {row[10] for row in rows} == {"Yeterli", "Sınırda", "Yetersiz", "Kararsız",
                                             "Analiz edilemedi"}
        assert header[1] == t("pdf.study.col.name", "tr")
        assert header[10] == t("pdf.study.col.status", "tr")

    def test_every_page_says_sayfa(self, shaft) -> None:
        _, _, tr = shaft
        pages = _pdf_pages(build_study_pdf_bytes(tr))
        for number, page in enumerate(pages, start=1):
            assert f"Sayfa {number}" in page
        assert t("pdf.study.title", "tr") in pages[0]     # the default title, in Turkish

    def test_summary_numbers_are_the_english_ones(self, shaft) -> None:
        _, en, tr = shaft
        _, en_rows = summary_table(en, "en")
        _, tr_rows = summary_table(tr, "tr")
        assert len(en_rows) == len(tr_rows)
        for e, r in zip(en_rows, tr_rows):
            assert e[0] == r[0] and e[1] == r[1] and e[3] == r[3].replace("—", "n/a")
            for c in (6, 7, 8, 9):
                assert _swap(r[c]).replace("—", "n/a") == e[c]

    def test_raw_summary_rows_do_not_depend_on_the_language(self, shaft) -> None:
        _, en, tr = shaft
        for e, r in zip(summary_rows(en), summary_rows(tr)):
            assert {k: v for k, v in e.items() if k != "note"} == {k: v for k, v in r.items() if k != "note"}
        dropped_en = [row["note"] for row in summary_rows(en) if row["status"] == "marginal"]
        dropped_tr = [row["note"] for row in summary_rows(tr) if row["status"] == "marginal"]
        assert dropped_en == dropped_tr == ["1 incomplete subgroup left out"]
        assert t("pdf.study.dropped.one", "tr", k=1) in [row[11] for row in summary_table(tr, "tr")[1]]

    def test_language_must_be_the_studys(self, shaft) -> None:
        _, en, tr = shaft
        with pytest.raises(ValueError):
            build_study_pdf_bytes(en, lang="tr")
        with pytest.raises(ValueError):
            build_study_pdf_bytes(tr, lang="en")
        with pytest.raises(ValueError):
            build_study_pdf_bytes(tr, lang="de")
        assert build_study_pdf_bytes(tr, lang="tr")[:5] == b"%PDF-"

    def test_untrusted_names_stay_text(self) -> None:
        names = ["<b>Çap</b> & {x}", "Boy {0} %s"]
        frame = pd.DataFrame({n: list(np.round(np.random.RandomState(i).normal(10, 0.3, 50), 4))
                              for i, n in enumerate(names)})
        specs = tuple(CharacteristicSpec(n, lsl=8.0, usl=12.0, unit="<i>mm</i>") for n in names) + (
            CharacteristicSpec("{missing}", lsl=1.0, usl=2.0),)
        study = run_study(frame, specs, StudyOptions(lang="tr"), source_name="a&b.csv")
        text = " ".join(_pdf_pages(build_study_pdf_bytes(
            study, StudyMeta(title="<b>T</b> {t}"), warnings=("<font color='red'>w</font>",))))
        for literal in ("<b>Çap</b> & {x}", "Boy {0} %s", "<i>mm</i>", "{missing}",
                        "<b>T</b> {t}", "<font color='red'>w</font>", "a&b.csv"):
            assert literal in text, literal


# ---------------------------------------------------------------------------
# (e) Command line
# ---------------------------------------------------------------------------
class TestCommandLine:
    def _run(self, tmp_path, capsys, lang):
        out = tmp_path / f"r_{lang}.pdf"
        summary = tmp_path / f"s_{lang}.csv"
        code = main(["study", str(WORKBOOK), "--out", str(out), "--summary", str(summary),
                     "--lang", lang])
        captured = capsys.readouterr()
        rows = list(csv.reader(io.StringIO(summary.read_bytes().decode("utf-8-sig"))))
        return code, captured, out, rows

    def test_turkish_console_and_report(self, tmp_path, capsys) -> None:
        code_en, en, _, csv_en = self._run(tmp_path, capsys, "en")
        code_tr, tr, out, csv_tr = self._run(tmp_path, capsys, "tr")
        assert code_en == code_tr == EXIT_PARTIAL
        header = tr.out.splitlines()[0].split()
        assert header[:3] == ["#", t("pdf.study.col.name", "tr"), t("pdf.study.col.unit", "tr")]
        assert t("pdf.study.col.status", "tr") in header
        assert "Analiz edilemedi" in tr.out and "Kararsız" in tr.out and "Yeterli" in tr.out
        assert t("cli.report", "tr", path="").strip() in tr.out
        assert t("cli.progress.many", "tr", k=7) in tr.err.splitlines()
        assert t("cli.failed", "tr", failed=1, total=7) in tr.err.splitlines()
        first = PdfReader(str(out)).pages[0].extract_text()
        assert "Yetersiz" in first and "Sayfa 1" in first
        # The CSV is for machines: the same in both languages, except the free
        # text of a failure reason, which the study writes in its language.
        assert csv_en[0] == csv_tr[0]
        note = csv_en[0].index("note")
        for e, r in zip(csv_en, csv_tr):
            assert e[:note] + e[note + 1:] == r[:note] + r[note + 1:]

    def test_unknown_language_is_a_usage_error(self, tmp_path, capsys) -> None:
        code = main(["study", str(WORKBOOK), "--out", str(tmp_path / "r.pdf"), "--lang", "de"])
        assert code == 2
        assert "--lang" in capsys.readouterr().err

    def test_english_is_the_default(self, tmp_path, capsys) -> None:
        code = main(["study", str(WORKBOOK), "--out", str(tmp_path / "r.pdf"), "--quiet"])
        assert code == EXIT_PARTIAL
        first = PdfReader(str(tmp_path / "r.pdf")).pages[0].extract_text()
        assert "Not analysed" in first and "Page 1" in first


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
class TestCharts:
    def _model(self):
        request, _ = scenario("process_unstable")
        return run_analysis(request).chart_models.location

    @staticmethod
    def _legend(fig) -> list[str]:
        return [txt.get_text() for txt in fig.axes[0].get_legend().get_texts()]

    def test_default_labels_are_unchanged(self) -> None:
        import matplotlib.pyplot as plt

        model = self._model()
        fig_a = chart_render.render_chart(model)
        fig_b = chart_render.render_chart(model, labels=None)
        try:
            assert self._legend(fig_a) == self._legend(fig_b)
            assert self._legend(fig_a)[0] == f"CL = {model.center_line:.4g}"
            assert "In-control observation" in self._legend(fig_a)
        finally:
            plt.close(fig_a)
            plt.close(fig_b)

    def test_turkish_chart_texts(self) -> None:
        import matplotlib.pyplot as plt

        model, labels = pdf_report._chart_for_lang(self._model(), "tr")
        assert model.title == t("chart.title.xbar_r", "tr")
        assert model.x_label == t("chart.x.subgroup", "tr")
        assert model.y_label == f"{t('chart.y.xbar_r', 'tr')} (mm)"
        fig = chart_render.render_chart(model, labels=labels)
        try:
            legend = self._legend(fig)
            assert legend[0].startswith("CL = ") and "," in legend[0]
            assert t("chart.legend.in_control", "tr") in legend
            assert t("chart.legend.beyond", "tr") in legend
            assert all(_residue(text) == [] for text in legend)
        finally:
            plt.close(fig)
        assert pdf_report._chart_for_lang(self._model(), "en") == (self._model(), None)

    @pytest.mark.parametrize("values", [(73.985, 74.03), (10000.001, 10000.005), (-0.5, 1.25)])
    def test_tick_labels_take_the_decimal_comma(self, values) -> None:
        """Same ticks and offset as English, only with the comma (also with an offset)."""
        import matplotlib.pyplot as plt

        def ticks(formatter=None):
            fig, ax = plt.subplots()
            ax.plot([0, 1], list(values))
            if formatter is not None:
                ax.yaxis.set_major_formatter(formatter)
            fig.canvas.draw()
            out = ([x.get_text() for x in ax.get_yticklabels()], ax.yaxis.get_offset_text().get_text())
            plt.close(fig)
            return out

        en_labels, en_offset = ticks()
        tr_labels, tr_offset = ticks(pdf_report._TickMarks("tr"))
        assert tr_labels == [_swap(x) for x in en_labels]
        assert tr_offset == _swap(en_offset)
        assert any("," in x for x in tr_labels)


# ---------------------------------------------------------------------------
# The committed Turkish sample report
# ---------------------------------------------------------------------------
SAMPLE_TR = ROOT / "docs" / "samples" / "study_shaft_tr.pdf"
SAMPLE_TITLE_TR = "Yeterlilik çalışması: tornalanmış mil (sentetik veri)"


def _first_page(reader: PdfReader) -> str:
    return re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC", "<time>", reader.pages[0].extract_text())


class TestSampleReport:
    def test_committed_sample_is_what_the_code_makes_today(self, shaft) -> None:
        loaded, _, tr = shaft
        fresh = build_study_pdf_bytes(tr, StudyMeta(title=SAMPLE_TITLE_TR, part_id="SHAFT-001"),
                                      warnings=loaded.warnings)
        committed = PdfReader(str(SAMPLE_TR))
        assert _first_page(committed) == _first_page(PdfReader(io.BytesIO(fresh)))
        assert len(committed.pages) == len(PdfReader(io.BytesIO(fresh)).pages)

    def test_committed_sample_is_turkish(self) -> None:
        pages = [page.extract_text() for page in PdfReader(str(SAMPLE_TR)).pages]
        first = pages[0]
        assert SAMPLE_TITLE_TR in first and "SHAFT-001" in first
        for status in ("Kararsız", "Yetersiz", "Sınırda", "Yeterli", "Analiz edilemedi"):
            assert status in first
        text = _cut_kept_english(re.sub(r"\s+", " ", " ".join(pages)))
        assert _residue(text) == []


class TestMainBranchTexts:
    """Texts the main branch's review wave added, in Turkish (rebase onto ccd6862)."""

    def test_small_sample_note_in_the_turkish_summary(self) -> None:
        frame = pd.DataFrame({"kısa": list(np.round(np.random.RandomState(2).normal(10, 0.3, 12), 4))})
        specs = (CharacteristicSpec("kısa", lsl=9.0, usl=11.0, subgroup_size=1),)
        en = run_study(frame, specs, StudyOptions())
        tr = run_study(frame, specs, StudyOptions(lang="tr"))
        assert summary_rows(en)[0]["note"] == t("pdf.study.small_sample", "en", n=12)
        assert summary_table(tr, "tr")[1][0][11] == t("pdf.study.small_sample", "tr", n=12)
        assert summary_table(en, "en")[1][0][11] == summary_rows(en)[0]["note"]

    def test_console_count_of_warnings_not_shown(self, capsys) -> None:
        from app import cli

        cli._print_warnings([f"w{i}" for i in range(cli.MAX_CONSOLE_WARNINGS + 3)], "tr")
        err = capsys.readouterr().err.splitlines()
        assert err[-1] == "warning: " + t("cli.more_warnings", "tr", more=3)
