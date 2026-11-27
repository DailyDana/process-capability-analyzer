"""Deterministic, rule-based interpretation engine.

Consumes a :class:`~app.capability.report.CapabilityReport` (the analysis result
carrying capability/performance indices, sigma levels, stability, normality, CI,
and reliability warnings) and produces an :class:`InterpretationReport` of
strictly separated statistical conclusions and engineering recommendations.

Design principles
-----------------
* **Deterministic & rule-based.** No LLM, no randomness. Same input -> same
  output, always. Every branch is unit-testable.
* **Facts vs advice are separated by type.** Conclusions describe the numbers;
  recommendations propose actions and cite their trigger. They live in separate
  lists.
* **No invented conclusions.** A rule only fires when the data it needs is
  present (e.g. Cp-vs-Cpk centering logic requires a two-sided spec so Cp exists).
* **Stability has priority.** If the process is unstable, a CRITICAL conclusion
  states capability must not be read as reliable evidence of future performance —
  but the numeric indices are retained, never nulled, and the process is never
  called "capable" on Cpk alone.
* **Thresholds are documented and configurable** via
  :class:`~app.interpret.thresholds.InterpretationThresholds`.

M5 introduces NO new statistics. It only reads validated M1-M3 quantities.
"""

from __future__ import annotations

from math import isfinite, isinf
from typing import Optional

from app.capability.report import CapabilityReport
from app.interpret.models import (
    ConclusionTopic,
    EngineeringRecommendation,
    InterpretationReport,
    RecommendationCategory,
    Severity,
    StatisticalConclusion,
)
from app.interpret.thresholds import CapabilityCategory, InterpretationThresholds
from app.i18n import DEFAULT_LANG, fmt_pct, fmt_spec, t as _t

__all__ = ["interpret", "interpret_capability_report"]


def _fmt(x: Optional[float], lang: str = DEFAULT_LANG) -> str:
    """Format a number for conclusion text without losing meaning.

    Infinities are ``+inf`` / ``-inf`` here, as the engine always wrote them in
    these sentences (``fmt_spec`` keeps Python's ``inf`` for English, which the
    headline and band sentences used).
    """
    if x is not None and isinf(x):
        return "+inf" if x > 0 else "-inf"
    return fmt_spec(x, ".3g", lang)


def interpret_capability_report(
    report: CapabilityReport,
    *,
    thresholds: InterpretationThresholds = InterpretationThresholds(),
    lang: str = DEFAULT_LANG,
) -> InterpretationReport:
    """Interpret a :class:`CapabilityReport` into structured conclusions/advice.

    The rules and their thresholds are documented in ``docs/FORMULAS.md`` §M5.
    ``lang`` selects the language of the texts (see :mod:`app.i18n`); codes,
    topics, severities and evidence do not depend on it.
    """
    conclusions: list[StatisticalConclusion] = []
    recommendations: list[EngineeringRecommendation] = []

    t = thresholds
    cap = report.capability
    perf = report.performance
    spec = report.spec
    two_sided = spec.is_two_sided

    # Track high-level state for the headline and for stability-priority logic.
    unstable = report.stability is not None and not report.stability.is_stable
    stability_assessed = report.stability is not None

    # -- 1. STABILITY (priority) ------------------------------------------------
    if not stability_assessed:
        conclusions.append(
            StatisticalConclusion(
                code="stability_not_assessed",
                topic=ConclusionTopic.STABILITY,
                severity=Severity.NOTICE,
                text=_t("concl.stability_not_assessed", lang),
            )
        )
    elif unstable:
        rule_ids = ", ".join(report.stability.triggered_rule_ids) or _t(
            "term.one_or_more_rules", lang
        )
        conclusions.append(
            StatisticalConclusion(
                code="process_unstable",
                topic=ConclusionTopic.STABILITY,
                severity=Severity.CRITICAL,
                text=_t("concl.process_unstable", lang, rule_ids=rule_ids),
                evidence={
                    "triggered_rule_ids": list(report.stability.triggered_rule_ids),
                    "n_violations": report.stability.n_violations,
                },
            )
        )
        recommendations.append(
            EngineeringRecommendation(
                code="rec_investigate_stability",
                category=RecommendationCategory.INVESTIGATE_STABILITY,
                severity=Severity.CRITICAL,
                text=_t("rec.rec_investigate_stability", lang),
                trigger_code="process_unstable",
            )
        )
    else:
        conclusions.append(
            StatisticalConclusion(
                code="process_stable",
                topic=ConclusionTopic.STABILITY,
                severity=Severity.INFO,
                text=_t("concl.process_stable", lang),
            )
        )

    # -- 2. ZERO VARIATION (guard before index banding) -------------------------
    zero_within = report.sigma_within is not None and report.sigma_within == 0.0
    zero_overall = report.sigma_overall == 0.0
    if zero_within or zero_overall:
        conclusions.append(
            StatisticalConclusion(
                code="zero_variation",
                topic=ConclusionTopic.ZERO_VARIATION,
                severity=Severity.WARNING,
                text=_t("concl.zero_variation", lang),
                evidence={
                    "sigma_within": report.sigma_within,
                    "sigma_overall": report.sigma_overall,
                },
            )
        )
        recommendations.append(
            EngineeringRecommendation(
                code="rec_verify_gauge",
                category=RecommendationCategory.VERIFY_GAUGE,
                severity=Severity.WARNING,
                text=_t("rec.rec_verify_gauge", lang),
                trigger_code="zero_variation",
            )
        )

    # -- 3. ONE-SIDED SPEC note -------------------------------------------------
    if not two_sided:
        which = _t("term.side.upper" if spec.usl is not None else "term.side.lower", lang)
        conclusions.append(
            StatisticalConclusion(
                code="one_sided_spec",
                topic=ConclusionTopic.ONE_SIDED_SPEC,
                severity=Severity.INFO,
                text=_t("concl.one_sided_spec", lang, which=which),
            )
        )

    # -- 4. CAPABILITY (Cpk, within) band --------------------------------------
    cpk = cap.cpk if cap else None
    cpk_cat = t.categorize(cpk)
    if cap is not None and cpk is not None:
        _emit_index_band(
            conclusions, topic=ConclusionTopic.CAPABILITY, label="Cpk", value=cpk,
            category=cpk_cat, thresholds=t, zero_variation=zero_within, lang=lang,
        )
    elif cap is None:
        # No within-subgroup sigma was supplied (e.g. unordered data with no
        # rational subgrouping). State this explicitly rather than silently
        # omitting the capability family.
        conclusions.append(
            StatisticalConclusion(
                code="within_capability_not_assessed",
                topic=ConclusionTopic.CAPABILITY,
                severity=Severity.NOTICE,
                text=_t("concl.within_capability_not_assessed", lang),
            )
        )
        recommendations.append(
            EngineeringRecommendation(
                code="rec_collect_ordered_data",
                category=RecommendationCategory.COLLECT_MORE_DATA,
                severity=Severity.NOTICE,
                text=_t("rec.rec_collect_ordered_data", lang),
                trigger_code="within_capability_not_assessed",
            )
        )

    # -- 5. PERFORMANCE (Ppk, overall) band ------------------------------------
    ppk = perf.cpk
    ppk_cat = t.categorize(ppk)
    if ppk is not None:
        _emit_index_band(
            conclusions, topic=ConclusionTopic.PERFORMANCE, label="Ppk", value=ppk,
            category=ppk_cat, thresholds=t, zero_variation=zero_overall, lang=lang,
        )

    # -- 6. CENTERING: Cp present and Cpk substantially below it ----------------
    if cap is not None and two_sided and cap.cp is not None and cpk is not None:
        cp = cap.cp
        if isfinite(cp) and isfinite(cpk) and cp > 0:
            gap = (cp - cpk) / cp
            if gap >= t.centering_gap_ratio:
                conclusions.append(
                    StatisticalConclusion(
                        code="off_center",
                        topic=ConclusionTopic.CENTERING,
                        severity=Severity.WARNING,
                        text=_t(
                            "concl.off_center", lang,
                            cpk=_fmt(cpk, lang), cp=_fmt(cp, lang), gap=fmt_pct(gap, 0, lang),
                        ),
                        evidence={"cp": cp, "cpk": cpk, "gap_ratio": gap},
                    )
                )
                recommendations.append(
                    EngineeringRecommendation(
                        code="rec_investigate_centering",
                        category=RecommendationCategory.INVESTIGATE_CENTERING,
                        severity=Severity.WARNING,
                        text=_t("rec.rec_investigate_centering", lang),
                        trigger_code="off_center",
                    )
                )
            else:
                conclusions.append(
                    StatisticalConclusion(
                        code="well_centered",
                        topic=ConclusionTopic.CENTERING,
                        severity=Severity.INFO,
                        text=_t(
                            "concl.well_centered", lang, cpk=_fmt(cpk, lang), cp=_fmt(cp, lang)
                        ),
                        evidence={"cp": cp, "cpk": cpk, "gap_ratio": gap},
                    )
                )

    # -- 7. EXCESSIVE VARIATION: low Cp AND low Cpk -----------------------------
    if cap is not None and two_sided and cap.cp is not None and cpk is not None:
        cp = cap.cp
        if (
            isfinite(cp) and isfinite(cpk)
            and cp < t.marginal_min and cpk < t.marginal_min
        ):
            conclusions.append(
                StatisticalConclusion(
                    code="excessive_variation",
                    topic=ConclusionTopic.SPEC_MARGIN,
                    severity=Severity.WARNING,
                    text=_t(
                        "concl.excessive_variation", lang,
                        cp=_fmt(cp, lang), cpk=_fmt(cpk, lang),
                        limit=fmt_spec(t.marginal_min, "g", lang),
                    ),
                    evidence={"cp": cp, "cpk": cpk},
                )
            )
            recommendations.append(
                EngineeringRecommendation(
                    code="rec_reduce_variation",
                    category=RecommendationCategory.REDUCE_VARIATION,
                    severity=Severity.WARNING,
                    text=_t("rec.rec_reduce_variation", lang),
                    trigger_code="excessive_variation",
                )
            )
            recommendations.append(
                EngineeringRecommendation(
                    code="rec_review_specification",
                    category=RecommendationCategory.REVIEW_SPECIFICATION,
                    severity=Severity.NOTICE,
                    text=_t("rec.rec_review_specification", lang),
                    trigger_code="excessive_variation",
                )
            )

    # -- 8. WITHIN vs OVERALL (drift): Ppk substantially worse than Cpk ---------
    if (
        cap is not None and cpk is not None and ppk is not None
        and isfinite(cpk) and isfinite(ppk) and cpk > 0
    ):
        drift = (cpk - ppk) / cpk
        if drift >= t.drift_gap_ratio:
            conclusions.append(
                StatisticalConclusion(
                    code="long_term_drift",
                    topic=ConclusionTopic.WITHIN_VS_OVERALL,
                    severity=Severity.WARNING,
                    text=_t(
                        "concl.long_term_drift", lang,
                        ppk=_fmt(ppk, lang), cpk=_fmt(cpk, lang), gap=fmt_pct(drift, 0, lang),
                    ),
                    evidence={"cpk": cpk, "ppk": ppk, "drift_ratio": drift},
                )
            )
            recommendations.append(
                EngineeringRecommendation(
                    code="rec_investigate_drift",
                    category=RecommendationCategory.INVESTIGATE_DRIFT,
                    severity=Severity.WARNING,
                    text=_t("rec.rec_investigate_drift", lang),
                    trigger_code="long_term_drift",
                )
            )
        else:
            conclusions.append(
                StatisticalConclusion(
                    code="within_overall_consistent",
                    topic=ConclusionTopic.WITHIN_VS_OVERALL,
                    severity=Severity.INFO,
                    text=_t(
                        "concl.within_overall_consistent", lang,
                        cpk=_fmt(cpk, lang), ppk=_fmt(ppk, lang),
                    ),
                    evidence={"cpk": cpk, "ppk": ppk, "drift_ratio": drift},
                )
            )

    # -- 9. SPEC MARGIN tight relative to spread (two-sided) --------------------
    if (
        two_sided and report.sigma_within is not None
        and report.sigma_within > 0 and spec.tolerance_width is not None
    ):
        band = t.spec_margin_tight_sigma * report.sigma_within
        if spec.tolerance_width < band:
            conclusions.append(
                StatisticalConclusion(
                    code="spec_margin_tight",
                    topic=ConclusionTopic.SPEC_MARGIN,
                    severity=Severity.NOTICE,
                    text=_t(
                        "concl.spec_margin_tight", lang,
                        width=_fmt(spec.tolerance_width, lang),
                        k=fmt_spec(t.spec_margin_tight_sigma, "g", lang),
                        band=_fmt(band, lang),
                    ),
                    evidence={
                        "tolerance_width": spec.tolerance_width,
                        "natural_band": band,
                        "sigma_within": report.sigma_within,
                    },
                )
            )

    # -- 10. SAMPLE-SIZE reliability -------------------------------------------
    if report.n_observations < t.min_observations:
        conclusions.append(
            StatisticalConclusion(
                code="small_sample",
                topic=ConclusionTopic.SAMPLE_SIZE,
                severity=Severity.WARNING,
                text=_t(
                    "concl.small_sample", lang,
                    n=report.n_observations, min_n=t.min_observations,
                ),
                evidence={"n_observations": report.n_observations},
            )
        )
        recommendations.append(
            EngineeringRecommendation(
                code="rec_collect_more_data",
                category=RecommendationCategory.COLLECT_MORE_DATA,
                severity=Severity.WARNING,
                text=_t("rec.rec_collect_more_data", lang),
                trigger_code="small_sample",
            )
        )
    if report.n_subgroups is not None and report.n_subgroups < t.min_subgroups:
        conclusions.append(
            StatisticalConclusion(
                code="few_subgroups",
                topic=ConclusionTopic.SAMPLE_SIZE,
                severity=Severity.NOTICE,
                text=_t(
                    "concl.few_subgroups", lang, n=report.n_subgroups, min_n=t.min_subgroups
                ),
                evidence={"n_subgroups": report.n_subgroups},
            )
        )

    # -- 11. NORMALITY ----------------------------------------------------------
    if report.normality is not None and report.normality.normal is False:
        conclusions.append(
            StatisticalConclusion(
                code="non_normal",
                topic=ConclusionTopic.NORMALITY,
                severity=Severity.WARNING,
                text=_t("concl.non_normal", lang),
                evidence={
                    "shapiro_p": report.normality.shapiro_p,
                },
            )
        )
        recommendations.append(
            EngineeringRecommendation(
                code="rec_check_distribution",
                category=RecommendationCategory.CHECK_DISTRIBUTION,
                severity=Severity.WARNING,
                text=_t("rec.rec_check_distribution", lang),
                trigger_code="non_normal",
            )
        )

    # -- 12. CONFIDENCE INTERVAL (Cpk) -----------------------------------------
    if report.cpk_ci is not None:
        ci = report.cpk_ci
        conclusions.append(
            StatisticalConclusion(
                code="cpk_confidence_interval",
                topic=ConclusionTopic.CONFIDENCE_INTERVAL,
                severity=Severity.INFO,
                text=_t(
                    "concl.cpk_confidence_interval", lang,
                    conf=fmt_pct(ci.confidence, 0, lang),
                    lower=_fmt(ci.lower, lang), upper=_fmt(ci.upper, lang),
                ),
                evidence={
                    "lower": ci.lower, "upper": ci.upper,
                    "confidence": ci.confidence, "approximate": ci.approximate,
                },
            )
        )

    # -- 13. RULE VIOLATIONS detail (factual) -----------------------------------
    if unstable and report.stability is not None and report.stability.triggered_rule_ids:
        conclusions.append(
            StatisticalConclusion(
                code="rule_violations_detail",
                topic=ConclusionTopic.RULE_VIOLATIONS,
                severity=Severity.WARNING,
                text=_t(
                    "concl.rule_violations_detail", lang,
                    rule_ids=", ".join(report.stability.triggered_rule_ids),
                    n=report.stability.n_violations,
                ),
                evidence={
                    "triggered_rule_ids": list(report.stability.triggered_rule_ids),
                    "n_violations": report.stability.n_violations,
                },
            )
        )

    # -- Maintain recommendation when everything looks good ---------------------
    # Gated on positive evidence across every axis (see _maybe_add_maintain):
    # zero variation, rejected normality and small samples all withhold the
    # advice rather than letting a flattering band speak louder than the data.
    _maybe_add_maintain(
        conclusions, recommendations, cap, cpk_cat, unstable, stability_assessed,
        thresholds=t,
        zero_variation=(zero_within or zero_overall),
        normality_rejected=(
            report.normality is not None and report.normality.normal is False
        ),
        insufficient_sample=(report.n_observations < t.min_observations),
        lang=lang,
    )

    headline = _build_headline(
        unstable=unstable, stability_assessed=stability_assessed,
        cpk=cpk, cpk_cat=cpk_cat, ppk=ppk, ppk_cat=ppk_cat,
        zero_variation=(zero_within or zero_overall),
        lang=lang,
    )

    return InterpretationReport(
        conclusions=tuple(conclusions),
        recommendations=tuple(recommendations),
        headline=headline,
    )


# Public alias: the CapabilityReport IS the analysis result M5 consumes.
interpret = interpret_capability_report


#: The threshold fields each band sentence quotes (no entry for UNDEFINED:
#: an undefined band has no wording, KeyError as before the catalogue).
_BAND_BOUNDS = {
    CapabilityCategory.INADEQUATE: ("marginal_min",),
    CapabilityCategory.MARGINAL: ("marginal_min", "capable_min"),
    CapabilityCategory.CAPABLE: ("capable_min", "excellent_min"),
    CapabilityCategory.EXCELLENT: ("excellent_min",),
}


def _emit_index_band(
    conclusions: list[StatisticalConclusion],
    *,
    topic: ConclusionTopic,
    label: str,
    value: float,
    category: CapabilityCategory,
    thresholds: InterpretationThresholds,
    zero_variation: bool,
    lang: str = DEFAULT_LANG,
) -> None:
    """Emit a factual band conclusion for a capability/performance index."""
    if zero_variation or isinf(value):
        # Zero-variation already produced its own dedicated conclusion.
        return
    sev = {
        CapabilityCategory.INADEQUATE: Severity.WARNING,
        CapabilityCategory.MARGINAL: Severity.NOTICE,
        CapabilityCategory.CAPABLE: Severity.INFO,
        CapabilityCategory.EXCELLENT: Severity.INFO,
        CapabilityCategory.UNDEFINED: Severity.INFO,
    }[category]
    code = f"{topic.value}_{category.value}"
    # No wording exists for an UNDEFINED band (KeyError, as before the catalogue).
    bounds = {
        name: fmt_spec(getattr(thresholds, name), "g", lang)
        for name in _BAND_BOUNDS[category]
    }
    text = _t(f"concl.{code}", lang, label=label, value=fmt_spec(value, ".3g", lang), **bounds)
    conclusions.append(
        StatisticalConclusion(
            code=code,
            topic=topic,
            severity=sev,
            text=text,
            evidence={"index": label, "value": value, "category": category.value},
        )
    )


def _maybe_add_maintain(
    conclusions: list[StatisticalConclusion],
    recommendations: list[EngineeringRecommendation],
    cap,
    cpk_cat: CapabilityCategory,
    unstable: bool,
    stability_assessed: bool,
    *,
    thresholds: InterpretationThresholds,
    zero_variation: bool = False,
    normality_rejected: bool = False,
    insufficient_sample: bool = False,
    lang: str = DEFAULT_LANG,
) -> None:
    """Add a MAINTAIN recommendation only when the evidence genuinely supports it.

    "Maintain current controls" is the strongest reassurance this tool emits, so
    it requires positive evidence on every axis, not merely a good-looking band:

    1. stability was **assessed** and the process is **stable**;
    2. a capability report exists with a **finite** Cpk in the CAPABLE or
       EXCELLENT band -- ``+inf`` from zero variation is NOT capability
       evidence, it is a measurement-resolution artifact (see below);
    3. the normality assumption was **not rejected** -- the Cpk-to-band mapping
       is normal-theory, so a rejected normality test undermines the very
       number the recommendation would rest on;
    4. the sample-size evidence is **sufficient** -- a flattering Cpk from a
       handful of observations has wide sampling variability.

    Conditions 2-4 were added during the hardening milestone. Previously a
    zero-variation dataset produced ``Cpk = +inf`` -> EXCELLENT -> "stable and
    capable, maintain current controls" **alongside** the contradictory
    "verify the gauge" warning. The recommendation must never be stronger than
    the evidence; when any gate fails we stay silent rather than advising, and
    the corresponding warning/conclusion carries the message instead.

    This gating changes only the ENGINEERING RECOMMENDATION. Statistical
    conclusions (including the index-band conclusions) are emitted elsewhere and
    are unaffected, preserving the strict conclusion/recommendation separation.
    """
    if not stability_assessed or unstable or cap is None:
        return
    if zero_variation:
        return  # +inf is an artifact, never capability evidence
    if normality_rejected or insufficient_sample:
        return  # advice would exceed the evidence
    cpk = getattr(cap, "cpk", None)
    if cpk is None or not isfinite(cpk):
        return
    if cpk_cat in (CapabilityCategory.CAPABLE, CapabilityCategory.EXCELLENT):
        recommendations.append(
            EngineeringRecommendation(
                code="rec_maintain",
                category=RecommendationCategory.MAINTAIN,
                severity=Severity.INFO,
                text=_t("rec.rec_maintain", lang),
                trigger_code="process_stable",
            )
        )


def _build_headline(
    *,
    unstable: bool,
    stability_assessed: bool,
    cpk: Optional[float],
    cpk_cat: CapabilityCategory,
    ppk: Optional[float],
    ppk_cat: CapabilityCategory,
    zero_variation: bool,
    lang: str = DEFAULT_LANG,
) -> str:
    """Build a single-sentence factual headline (a conclusion, never advice)."""
    if zero_variation:
        return _t("headline.zero_variation", lang)
    if unstable:
        return _t("headline.unstable", lang)
    stab_txt = _t(
        "term.headline_stab.stable" if stability_assessed else "term.headline_stab.not_assessed",
        lang,
    )
    if cpk is None:
        return _t("headline.no_cpk", lang, stab=stab_txt)
    return _t(
        "headline.cpk", lang,
        stab=stab_txt,
        cpk=fmt_spec(cpk, ".3g", lang),
        cat=_t(f"term.cat.{cpk_cat.value}", lang),
    )
