"""English message catalogue (the original texts, character for character).

Every value is a ``str.format`` template. The wording is frozen by the golden
files in ``tests/fixtures/golden/``: changing a value here changes the English
reports and fails those tests.
"""

from __future__ import annotations

__all__ = ["CATALOG"]

CATALOG: dict[str, str] = {
    # ------------------------------------------------------------------
    # Embedded fragments
    # ------------------------------------------------------------------
    "term.na": "n/a",
    "term.one_or_more_rules": "one or more rules",
    "term.side.upper": "upper (USL only)",
    "term.side.lower": "lower (LSL only)",
    "term.cat.inadequate": "inadequate",
    "term.cat.marginal": "marginal",
    "term.cat.capable": "capable",
    "term.cat.excellent": "excellent",
    "term.cat.undefined": "undefined",
    "term.headline_stab.stable": "stable",
    "term.headline_stab.not_assessed": "stability not assessed",
    "term.reason.none_recorded": "none recorded",
    "term.reason.not_recorded": "no reason recorded",
    "term.limit.lsl": "LSL",
    "term.limit.usl": "USL",
    "term.limit.nominal": "Nominal",
    "term.chart.xbar_r": "X-bar/R",
    "term.chart.xbar_s": "X-bar/S",
    "term.chart.imr": "I-MR",
    # ------------------------------------------------------------------
    # Interpretation engine: headline
    # ------------------------------------------------------------------
    "headline.zero_variation": (
        "Zero observed variation — capability indices are undefined (+inf); "
        "verify gauge resolution and data before interpreting."
    ),
    "headline.unstable": (
        "Process is statistically UNSTABLE; capability indices are retained "
        "but are not reliable evidence of future performance until the "
        "process is brought into control."
    ),
    "headline.no_cpk": (
        "Process {stab}; within-subgroup capability (Cpk) not assessed "
        "— only overall performance (Ppk) is reported for these data."
    ),
    "headline.cpk": "Process {stab}; Cpk = {cpk} ({cat}) on the evaluated data.",
    # ------------------------------------------------------------------
    # Interpretation engine: statistical conclusions
    # ------------------------------------------------------------------
    "concl.stability_not_assessed": (
        "Process stability has not been assessed (no SPC control-rule "
        "evaluation was supplied). Capability indices assume a stable "
        "process, so their predictive validity is unconfirmed."
    ),
    "concl.process_unstable": (
        "The process is statistically UNSTABLE: SPC control rules "
        "({rule_ids}) detected out-of-control signals. Capability and "
        "performance indices must NOT be interpreted as reliable "
        "evidence of future process performance while the process is "
        "out of control. The numeric indices are retained below but "
        "are not trustworthy until the process is stabilized."
    ),
    "concl.process_stable": (
        "The process shows no SPC control-rule violations on the "
        "evaluated chart(s); it is statistically stable, so capability "
        "indices can be interpreted as evidence of process behaviour."
    ),
    "concl.zero_variation": (
        "Observed variation is zero, so capability indices are "
        "mathematically +inf. Zero spread almost always indicates "
        "insufficient measurement resolution or a data-entry issue "
        "rather than a genuinely variation-free process. Note that "
        "a flat series of 15 or more points also triggers control "
        "rule N7 (15 consecutive points within 1 sigma): on "
        "zero-variation data that signal means stratification / "
        "inadequate gauge resolution, NOT an ordinary process shift "
        "requiring a hunt for an assignable cause in the process "
        "itself."
    ),
    "concl.one_sided_spec": (
        "The characteristic has a one-sided {which} specification. "
        "Cp and Pp (which require both limits) are undefined and are "
        "not reported; capability is expressed by the single-sided "
        "index (Cpk = Cpu or Cpl as applicable)."
    ),
    "concl.within_capability_not_assessed": (
        "Within-subgroup capability (Cp/Cpk) was NOT assessed: no "
        "valid within-subgroup variation estimate was available, "
        "which is the case when the measurements are not in "
        "production/time order and rational subgrouping cannot be "
        "assumed. Only overall performance (Pp/Ppk) is reported "
        "below; no statement about short-term process capability "
        "can be made from these data."
    ),
    "concl.capability_inadequate": (
        "{label} = {value} is below {marginal_min}: the process does not meet the "
        "specification with adequate margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.capability_marginal": (
        "{label} = {value} is in the marginal band [{marginal_min}, "
        "{capable_min}): barely adequate, with little safety "
        "margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.capability_capable": (
        "{label} = {value} is in the capable band [{capable_min}, "
        "{excellent_min}): the process meets the specification "
        "with reasonable margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.capability_excellent": (
        "{label} = {value} is at or above {excellent_min}: the process meets the "
        "specification with substantial margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.performance_inadequate": (
        "{label} = {value} is below {marginal_min}: the process does not meet the "
        "specification with adequate margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.performance_marginal": (
        "{label} = {value} is in the marginal band [{marginal_min}, "
        "{capable_min}): barely adequate, with little safety "
        "margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.performance_capable": (
        "{label} = {value} is in the capable band [{capable_min}, "
        "{excellent_min}): the process meets the specification "
        "with reasonable margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.performance_excellent": (
        "{label} = {value} is at or above {excellent_min}: the process meets the "
        "specification with substantial margin. (Category bands are an "
        "engineering interpretation convention, not a statistical law.)"
    ),
    "concl.off_center": (
        "Cpk ({cpk}) is materially below Cp ({cp}) "
        "— a {gap} shortfall — which indicates the "
        "process mean is off-centre within the specification, "
        "not that the process is inherently too variable."
    ),
    "concl.well_centered": (
        "Cpk ({cpk}) is close to Cp ({cp}); the "
        "process is reasonably centred within the specification."
    ),
    "concl.excessive_variation": (
        "Both Cp ({cp}) and Cpk ({cpk}) are below "
        "{limit}. Even perfectly centred, the process "
        "spread is too wide for the specification: the limiting "
        "factor is process variation (or a tight tolerance), not "
        "centring."
    ),
    "concl.long_term_drift": (
        "Overall performance Ppk ({ppk}) is materially worse "
        "than short-term capability Cpk ({cpk}) — a "
        "{gap} gap. Within-subgroup variation is "
        "smaller than the total variation, which is the signature "
        "of between-subgroup drift or shifts over the study period."
    ),
    "concl.within_overall_consistent": (
        "Short-term Cpk ({cpk}) and long-term Ppk "
        "({ppk}) are close, indicating consistent behaviour "
        "with little between-subgroup drift over the study period."
    ),
    "concl.spec_margin_tight": (
        "The specification width ({width}) is "
        "narrower than the process's natural "
        "{k}-sigma band "
        "({band}); the tolerance is tight relative to the "
        "current process spread."
    ),
    "concl.small_sample": (
        "Only {n} observations were used "
        "(< {min_n}). Capability indices computed from "
        "small samples have wide confidence intervals and can be "
        "misleading."
    ),
    "concl.few_subgroups": (
        "Only {n} rational subgroups were used "
        "(< {min_n}); the within-subgroup sigma estimate and "
        "the stability picture rest on limited data."
    ),
    "concl.non_normal": (
        "The normality test rejects the assumption of a normal "
        "distribution. Cp/Cpk/Pp/Ppk and their PPM/sigma-level "
        "translations assume normality, so their probability "
        "interpretation is unreliable for these data."
    ),
    "concl.cpk_confidence_interval": (
        "The approximate {conf} confidence "
        "interval for Cpk is [{lower}, {upper}]. "
        "This is a large-sample normal approximation, not an exact "
        "interval, and its assumptions (normality, stability) must "
        "hold for it to be valid."
    ),
    "concl.rule_violations_detail": (
        "SPC control-rule violations were detected: "
        "{rule_ids} "
        "({n} violation(s) total)."
    ),
    "concl.autocorrelated_observations.positive": (
        "The individual readings are autocorrelated: lag-1 r1 = {r1}, outside "
        "+/-{bound} (approximate {conf} bound for an independent "
        "series of {n}). "
        "Consecutive readings are alike, so the moving range understates the process "
        "spread: the I-MR limits are narrower than they should be and out-of-control "
        "signals may be false alarms. Cp/Cpk, which use the same within sigma, are "
        "overstated."
    ),
    "concl.autocorrelated_observations.negative": (
        "The individual readings are autocorrelated: lag-1 r1 = {r1}, outside "
        "+/-{bound} (approximate {conf} bound for an independent "
        "series of {n}). "
        "Consecutive readings alternate, so the moving range overstates the process "
        "spread: the I-MR limits are wider than they should be and real signals may "
        "be missed. Cp/Cpk are understated."
    ),
    # ------------------------------------------------------------------
    # Interpretation engine: engineering recommendations
    # ------------------------------------------------------------------
    "rec.rec_investigate_stability": (
        "Investigate and eliminate the assignable (special) causes "
        "behind the SPC signals before optimizing or quoting "
        "capability. Stabilize the process first, then re-assess "
        "capability on in-control data."
    ),
    "rec.rec_verify_gauge": (
        "Verify the gauge resolution and the raw measurement records: "
        "confirm the readings are not rounded or duplicated before "
        "trusting any capability index computed from zero variation."
    ),
    "rec.rec_collect_ordered_data": (
        "To obtain Cp/Cpk and a stability verdict, collect (or "
        "confirm) measurements in production/time order using "
        "rational subgroups, so that within-subgroup variation "
        "reflects common cause only."
    ),
    "rec.rec_investigate_centering": (
        "The potential capability (Cp) is adequate but is not "
        "being realized because the process is off-centre. "
        "Investigate the process aim and consider shifting the "
        "process mean toward the specification nominal to "
        "recover capability."
    ),
    "rec.rec_reduce_variation": (
        "Because potential capability itself is inadequate, "
        "centring adjustments alone cannot make the process "
        "capable. Reduce common-cause variation (tooling, "
        "fixturing, material consistency, machine condition) or, "
        "with the customer, review whether the tolerance is "
        "achievable for this process."
    ),
    "rec.rec_review_specification": (
        "If the process variation reflects the true capability of "
        "the equipment, evaluate whether the specification width is "
        "appropriate for the process — an unachievably tight "
        "tolerance is a design/tolerancing issue, not a process "
        "defect."
    ),
    "rec.rec_investigate_drift": (
        "The short-term process is tighter than its long-term "
        "behaviour. Investigate sources of between-subgroup "
        "variation: tool wear and setup drift, batch-to-batch "
        "material differences, and machine/operator/shift or "
        "environmental (temperature/humidity) effects over time."
    ),
    "rec.rec_collect_more_data": (
        "Collect additional rational subgroups before drawing firm "
        "capability conclusions; a larger, representative sample will "
        "narrow the capability confidence interval."
    ),
    "rec.rec_check_distribution": (
        "Investigate the distributional behaviour before relying on "
        "normal-theory capability: check for mixtures, skew, or "
        "boundedness, and consider a distribution-appropriate "
        "capability method or a validated transformation."
    ),
    "rec.rec_maintain": (
        "The process is stable and capable. Maintain current controls "
        "and continue SPC monitoring to detect any future shift or "
        "drift early."
    ),
    "rec.rec_address_autocorrelation.positive": (
        "Find what links consecutive parts (tool wear, temperature, material lot, "
        "sampling faster than the process changes). Sampling less often, or charting "
        "subgroup averages over a longer interval, restores independence; otherwise "
        "treat the I-MR signals as provisional."
    ),
    "rec.rec_address_autocorrelation.negative": (
        "Look for over-adjustment after each reading, or for two alternating streams "
        "(fixtures, cavities, spindles) merged into one series; chart each stream on "
        "its own."
    ),
    # ------------------------------------------------------------------
    # Analysis service (app.services.analysis)
    # ------------------------------------------------------------------
    "analysis.err.too_few_values": (
        "At least 2 valid measurements are required to run an analysis; "
        "got {n}."
    ),
    "analysis.err.non_finite": (
        "The measurement series still contains missing or non-finite values. "
        "Clean the data before running the analysis."
    ),
    "analysis.err.imr_too_few": "The I-MR chart needs at least 2 observations.",
    "analysis.warn.limits_imported": (
        "Control limits were imported and applied to these data; nothing was re-estimated."
    ),
    "analysis.warn.limits_imported_from.reading": (
        "Control limits were imported (set from {n} readings) and applied to these data; "
        "nothing was re-estimated."
    ),
    "analysis.warn.limits_imported_from.subgroup": (
        "Control limits were imported (set from {n} subgroups) and applied to these data; "
        "nothing was re-estimated."
    ),
    "analysis.warn.limits_baseline.reading": (
        "Control limits were estimated from {k} reading(s) among the first "
        "{first} (Phase I) and applied to all {n}."
    ),
    "analysis.warn.limits_baseline.subgroup": (
        "Control limits were estimated from {k} subgroup(s) among the first "
        "{first} (Phase I) and applied to all {n}."
    ),
    "analysis.warn.point_excluded.reading": (
        "Reading {pos} left out of the control limits. Reason: {reason}."
    ),
    "analysis.warn.point_excluded.subgroup": (
        "Subgroup {pos} left out of the control limits. Reason: {reason}."
    ),
    "analysis.warn.baseline_unstable.reading": (
        "The baseline is not stable yet: {k} signal(s) fall within it. Find the cause, leave "
        "those readings out with the reason, and recompute until the baseline shows no signal."
    ),
    "analysis.warn.baseline_unstable.subgroup": (
        "The baseline is not stable yet: {k} signal(s) fall within it. Find the cause, leave "
        "those subgroups out with the reason, and recompute until the baseline shows no signal."
    ),
    "analysis.warn.unordered": (
        "Measurements are NOT attested to be in production/time order, so "
        "they are treated as an unordered sample: Cp/Cpk (within-subgroup "
        "capability) are not reported because rational subgrouping cannot "
        "be assumed, and the control charts are shown for reference only "
        "rather than as a stability verdict. Pp/Ppk (overall performance) "
        "remain valid. Confirm the time order to enable full SPC analysis."
    ),
    "analysis.warn.no_spec": (
        "No specification limits were provided, so capability/performance "
        "indices and the engineering interpretation cannot be computed. "
        "SPC charts and stability analysis are still available."
    ),
    "phase.imported": "imported (frozen), nothing re-estimated from these data",
    "phase.baseline": "estimated from {nb} baseline point(s), applied to all {n}",
    "phase.left_out": "; left out of the baseline: {items}",
    "phase.left_out_item": "{pos} ({reason})",
    # ------------------------------------------------------------------
    # Study service (app.services.study)
    # ------------------------------------------------------------------
    "study.err.not_a_number": "{label} must be a number; got {value}.",
    "study.err.unknown_chart": "Unknown control chart {chart}.",
    "study.err.subgroup_size": (
        "The subgroup size must be a whole number of at least 1; got {value}."
    ),
    "study.err.imr_subgroup": (
        "The I-MR chart works on individual readings (subgroup size 1), "
        "but a subgroup size of {size} was given."
    ),
    "study.err.xbar_subgroup": (
        "The {chart} chart needs subgroups of at least 2 readings, "
        "but the subgroup size is {size}."
    ),
    "study.err.duplicate": "Duplicate characteristic '{name}'.",
    "study.err.no_limits": (
        "No specification limits were given for '{name}'; at least an LSL or a USL is needed."
    ),
    "study.err.invalid_spec_detail": "The specification of '{name}' is not valid: {detail}",
    "study.err.invalid_spec": "The specification of '{name}' is not valid.",
    "study.err.column_missing": "Column '{name}' was not found in the data.",
    "study.err.column_duplicate": "Column '{name}' appears more than once in the data.",
    "study.err.no_complete_subgroup": (
        "Column '{name}' has {n_valid} valid measurement(s), but no complete subgroup of "
        "{size} consecutive rows: every block of {size} rows has a blank or invalid cell "
        "or is cut short by the end of the column."
    ),
    "study.err.no_characteristics": (
        "No characteristics were specified, so there is nothing to analyse."
    ),
    "study.err.none_analysed": "None of the {n} characteristic(s) could be analysed.",
    # ------------------------------------------------------------------
    # PDF reports (app.reporting.pdf_report, app.reporting.study_pdf).
    # Values used in a Paragraph are ReportLab markup (trusted; untrusted
    # parts enter through placeholders, already escaped); table labels and
    # cells are plain text.
    # ------------------------------------------------------------------
    "pdf.truncated": " … [truncated, {n} more characters]",
    "pdf.kv.field": "Field",
    "pdf.kv.value": "Value",
    "pdf.cover.title": "SPC / Process Capability Analysis Report",
    "pdf.cover.generated": "Report generated",
    "pdf.cover.sample_size": "Sample size (N)",
    "pdf.cover.stability": "Process stability",
    "pdf.cover.cpk": "Cpk (within)",
    "pdf.cover.ppk": "Ppk (overall)",
    "pdf.cover.stab.not_assessed": "NOT ASSESSED",
    "pdf.cover.stab.stable": "STABLE",
    "pdf.cover.stab.unstable": "UNSTABLE",
    "pdf.cover.executive_summary": "Executive summary",
    "pdf.cover.stability_caution": (
        "<font color='{red}'><b>Stability caution:</b> the process is out "
        "of statistical control. Capability and performance indices in this "
        "report are reported unchanged but must not be interpreted as "
        "reliable evidence of future process performance until the special "
        "causes are removed.</font>"
    ),
    "pdf.cover.severity": (
        "Overall interpretation severity: "
        "<b>{severity}</b>. Full statistical "
        "conclusions and engineering recommendations appear in sections 5-6."
    ),
    "pdf.meth.h": "1. Data &amp; Methodology",
    "pdf.meth.observations": "Observations analysed",
    "pdf.meth.n_subgroups": "Number of subgroups",
    "pdf.meth.nominal": "Nominal / target",
    "pdf.meth.unit": "Measurement unit",
    "pdf.meth.spec_type": "Specification type",
    "pdf.meth.two_sided": "two-sided",
    "pdf.meth.one_sided": "one-sided",
    "pdf.meth.excluded_h": "Excluded observations",
    "pdf.meth.excluded_more": (
        "… and {hidden} more excluded observation notes not listed "
        "(all are counted in the table above)."
    ),
    "pdf.desc.h": "2. Descriptive Statistics",
    "pdf.desc.none": "Descriptive statistics were not provided.",
    "pdf.desc.mean": "Mean",
    "pdf.desc.median": "Median",
    "pdf.desc.std": "Standard deviation (s)",
    "pdf.desc.variance": "Variance",
    "pdf.desc.min": "Minimum",
    "pdf.desc.max": "Maximum",
    "pdf.desc.range": "Range",
    "pdf.desc.note": (
        "Sample statistics with Bessel's correction (ddof = 1). Values are "
        "rounded for display; all calculations retain full precision."
    ),
    "pdf.spc.h": "3. SPC Analysis",
    "pdf.spc.not_assessed": "Process stability was not assessed for this analysis.",
    "pdf.spc.stable": (
        "<font color='{green}'><b>Process is statistically STABLE</b> — no "
        "control-rule violations detected.</font>"
    ),
    "pdf.spc.unstable": (
        "<font color='{red}'><b>Process is statistically UNSTABLE</b> — "
        "{n} violation(s); rules triggered: "
        "{rules}.</font>"
    ),
    "pdf.spc.cl": "Center line (CL)",
    "pdf.spc.ucl": "Upper control limit (UCL)",
    "pdf.spc.lcl": "Lower control limit (LCL)",
    "pdf.spc.points": "Points plotted",
    "pdf.spc.beyond": "Points beyond limits",
    "pdf.spc.violations_h": "Rule violations",
    "pdf.spc.no_violations": "No SPC rule violations detected.",
    "pdf.viol.rule_id": "Rule ID",
    "pdf.viol.rule_name": "Rule name",
    "pdf.viol.rule_set": "Rule set",
    "pdf.viol.direction": "Direction",
    "pdf.viol.affected": "Affected obs.",
    "pdf.viol.explanation": "Explanation",
    "pdf.viol.more": " … (+{n} more)",
    "pdf.cap.h": "4. Capability &amp; Performance",
    "pdf.cap.important": (
        "<font color='{red}'><b>Important:</b> the process is unstable; "
        "the indices below do not constitute trustworthy evidence of future "
        "performance (see section 3).</font>"
    ),
    "pdf.cap.within_h": "Within-subgroup capability (short-term)",
    "pdf.cap.within_note": (
        "Estimated from within-subgroup variation only — the process's inherent "
        "capability if it held still. Question answered: <i>can the stable "
        "process meet the specification?</i>"
    ),
    "pdf.cap.no_within": (
        "No within-subgroup sigma was available for this data regime; "
        "Cp/Cpk are not reported."
    ),
    "pdf.cap.sigma_within": "sigma (within)",
    "pdf.cap.zbench_within": "Sigma level / Z-bench (within)",
    "pdf.cap.dpmo_within": "DPMO (within)",
    "pdf.cap.overall_h": "Overall process performance (long-term)",
    "pdf.cap.overall_note": (
        "Estimated from the total variation of all observations, including "
        "drift and shifts between subgroups. Question answered: <i>how did the "
        "process actually perform over the whole study?</i>"
    ),
    "pdf.cap.sigma_overall": "sigma (overall)",
    "pdf.cap.zbench_overall": "Sigma level / Z-bench (overall)",
    "pdf.cap.dpmo_overall": "DPMO (overall)",
    "pdf.cap.ci_h": "Cpk confidence interval",
    "pdf.cap.ci": (
        "Approximate {conf} interval: "
        "[{lower}, {upper}] "
        "(Bissell 1990 / Montgomery large-sample normal approximation — "
        "<b>not an exact interval</b>)."
    ),
    "pdf.cap.warnings_h": "Reliability warnings",
    "pdf.norm.label": "Normality:",
    "pdf.norm.not_rejected": "not rejected",
    "pdf.norm.rejected": "REJECTED",
    "pdf.norm.untestable": "not testable",
    "pdf.concl.h": "5. Statistical Conclusions",
    "pdf.concl.note": (
        "Factual statements produced by the deterministic rule-based "
        "interpretation engine. These describe what the numbers say; they "
        "contain no advice."
    ),
    "pdf.concl.code": "Code",
    "pdf.concl.topic": "Topic",
    "pdf.concl.severity": "Severity",
    "pdf.concl.text": "Conclusion",
    "pdf.rec.h": "6. Engineering Recommendations",
    "pdf.rec.note": (
        "Suggested actions tied to the identified conditions. These are "
        "engineering judgments, <b>not statistical facts</b>; each cites the "
        "conclusion that triggered it."
    ),
    "pdf.rec.none": "No specific actions are indicated.",
    "pdf.rec.code": "Code",
    "pdf.rec.trigger": "Trigger",
    "pdf.rec.severity": "Severity",
    "pdf.rec.text": "Recommended action",
    "pdf.app.h": "7. Technical Appendix",
    "pdf.app.intro": (
        "The complete controlled methodology — every formula, constant, "
        "assumption, convention flag, and literature reference used by this "
        "analysis — is maintained in the project document "
        "<b>docs/FORMULAS.md</b>. That document is the single authoritative "
        "source; this appendix summarizes the conventions relevant to reading "
        "this report and deliberately does not duplicate the formula "
        "derivations."
    ),
    "pdf.app.sigmas": (
        "<b>Cp/Cpk vs Pp/Ppk:</b> Cp/Cpk use within-subgroup (short-term) sigma "
        "(R-bar/d2, S-bar/c4, pooled, or MR-bar/d2 depending on regime); Pp/Ppk "
        "use the overall (long-term) sample standard deviation of all pooled "
        "observations. They are never interchanged."
    ),
    "pdf.app.stability_first": (
        "<b>Stability before capability:</b> SPC control rules are evaluated "
        "before capability. Capability indices computed on an unstable process "
        "are reported but explicitly caveated."
    ),
    "pdf.app.limits": (
        "<b>Control limits:</b> Shewhart 3-sigma limits from the published "
        "control-chart constants (Montgomery Appendix VI / ASTM STP-15D), "
        "computed by the validated limit calculators."
    ),
    "pdf.app.run_rules": (
        "<b>Run rules:</b> Western Electric (4 rules) and Nelson (8 rules) are "
        "implemented as distinct sets with their canonical run lengths "
        "(e.g. WE4 = 8 points on one side; Nelson N2 = 9)."
    ),
    "pdf.app.ci": (
        "<b>Cpk confidence interval:</b> Bissell (1990) / Montgomery eq. {eq} "
        "large-sample normal approximation; approximate by construction and "
        "invalid under non-normality or instability (caveats attached)."
    ),
    "pdf.app.bands": (
        "<b>Capability bands</b> (inadequate &lt; {marginal_min} ≤ marginal &lt; {capable_min} ≤ "
        "capable &lt; {excellent_min} ≤ excellent) are configurable engineering "
        "interpretation conventions, not universal statistical laws."
    ),
    "pdf.app.zero_variation": (
        "<b>Zero variation:</b> indices are reported as +inf sentinels with a "
        "gauge-resolution warning; they are never silently dropped."
    ),
    "pdf.app.references": "Primary references: ",
    "pdf.calc.h": "8. Calculations",
    "pdf.calc.intro": (
        "Each reported index, with its formula, the inputs filled in and the source. "
        "Numbers are shown to {digits} significant digits; the results are computed at full precision."
    ),
    "pdf.calc.quantity": "Quantity",
    "pdf.calc.formula": "Formula",
    "pdf.calc.numbers": "With the numbers",
    "pdf.calc.value": "Value",
    "pdf.calc.source": "Source",
    # Study report (app.reporting.study_pdf)
    "pdf.study.title": "Process Capability Study",
    "pdf.study.unnamed": "(unnamed)",
    "pdf.study.page": "Page {n}",
    "pdf.study.summary_h": "Summary",
    "pdf.study.summary_note": (
        "Worst first: by status, then by the smaller of Cpk and Ppk. "
        "Cp/Cpk use the within-subgroup sigma, Pp/Ppk the overall sigma."
    ),
    "pdf.study.rounding": (
        "Indices are rounded for display. Status uses the unrounded indices: "
        "{raw} shows as {shown} but is below the {limit} limit."
    ),
    "pdf.study.col.name": "Characteristic",
    "pdf.study.col.unit": "Unit",
    "pdf.study.col.chart": "Chart",
    "pdf.study.col.stable": "Stable",
    "pdf.study.col.status": "Status",
    "pdf.study.col.note": "Note",
    "pdf.study.yes": "yes",
    "pdf.study.no": "no",
    "pdf.study.dropped.one": "{k} incomplete subgroup left out",
    "pdf.study.dropped.many": "{k} incomplete subgroups left out",
    "pdf.study.small_sample": "small sample (n = {n})",
    "pdf.study.more.notes": "… and {n} more notes not listed.",
    "pdf.study.more.columns": "… and {n} more columns not listed.",
    "pdf.study.more.characteristics": "… and {n} more characteristics not listed.",
    "pdf.study.part_id": "Part ID",
    "pdf.study.customer": "Customer",
    "pdf.study.prepared_by": "Prepared by",
    "pdf.study.source_file": "Source file",
    "pdf.study.characteristics": "Characteristics",
    "pdf.study.unspecified": "Columns without a specification",
    "pdf.study.loader_notes": "Notes from reading the files",
    "pdf.study.notes_h": "Notes",
    "pdf.study.not_analysed_h": "Not analysed",
    "pdf.study.failed_intro": "These characteristics have a specification but could not be analysed:",
    "pdf.study.no_reason": "No reason was given.",
    "pdf.study.unspecified_intro": (
        "These data columns have no row in the specification table and were not analysed:"
    ),
    "pdf.study.loader_intro": (
        "What the loader noticed in the data and specification files "
        "(values it could not read with certainty, ignored columns, rows with errors)."
    ),
    "pdf.study.status": "Status:",
    # Status of a characteristic in a study (StudyStatus.value), worst first
    "status.failed": "Not analysed",
    "status.indeterminate": "Not assessable",
    "status.unstable": "Unstable",
    "status.not_capable": "Not capable",
    "status.marginal": "Marginal",
    "status.capable": "Capable",
    # Report metadata rows (app.reporting.bundle)
    "meta.characteristic": "Characteristic",
    "meta.unit": "Unit",
    "meta.part_id": "Part ID",
    "meta.machine": "Machine",
    "meta.operator": "Operator",
    "meta.timestamp": "Timestamp",
    "meta.source_file": "Source file",
    "meta.notes": "Notes",
    "meta.data_regime": "Data regime",
    "meta.chart_type": "Control chart",
    "meta.subgroup_size": "Subgroup size (n)",
    "meta.n_subgroups": "Number of subgroups",
    "meta.within_estimator": "Within-sigma estimator",
    "meta.rule_set": "SPC rule set",
    "meta.control_limits": "Control limits",
    "meta.n_input_rows": "Input rows",
    "meta.n_used": "Observations used",
    "meta.n_excluded": "Observations excluded",
    # Enum values shown in reports; English shows the value itself
    "regime.subgrouped": "subgrouped",
    "regime.individuals": "individuals",
    "regime.unordered": "unordered",
    "estimator.auto": "auto",
    "estimator.rbar_d2": "rbar_d2",
    "estimator.sbar_c4": "sbar_c4",
    "estimator.pooled": "pooled",
    "estimator.mr_d2": "mr_d2",
    "rule_set.western_electric": "western_electric",
    "rule_set.nelson": "nelson",
    "rule_set.all": "all",
    "direction.upper": "upper",
    "direction.lower": "lower",
    "direction.up": "up",
    "direction.down": "down",
    "direction.none": "none",
    "severity.info": "info",
    "severity.notice": "notice",
    "severity.warning": "warning",
    "severity.critical": "critical",
    "severity_upper.info": "INFO",
    "severity_upper.notice": "NOTICE",
    "severity_upper.warning": "WARNING",
    "severity_upper.critical": "CRITICAL",
    "topic.stability": "stability",
    "topic.capability": "capability",
    "topic.performance": "performance",
    "topic.centering": "centering",
    "topic.within_vs_overall": "within_vs_overall",
    "topic.spec_margin": "spec_margin",
    "topic.one_sided_spec": "one_sided_spec",
    "topic.sample_size": "sample_size",
    "topic.normality": "normality",
    "topic.confidence_interval": "confidence_interval",
    "topic.rule_violations": "rule_violations",
    "topic.zero_variation": "zero_variation",
    "topic.sigma_level": "sigma_level",
    "topic.independence": "independence",
    "topic.measurement_system": "measurement_system",
    "topic.discrimination": "discrimination",
    "topic.measurement_consistency": "measurement_consistency",
    # Run rules (app.spc.rules): name and fixed definition, by rule ID
    "rule.WE1.name": "One point beyond 3 sigma",
    "rule.WE1.text": (
        "A single point beyond a control limit (3 sigma) indicates a special cause."
    ),
    "rule.WE2.name": "Two of three consecutive points beyond 2 sigma (same side)",
    "rule.WE2.text": (
        "Two of three consecutive points lie beyond 2 sigma on the same side of the center line."
    ),
    "rule.WE3.name": "Four of five consecutive points beyond 1 sigma (same side)",
    "rule.WE3.text": (
        "Four of five consecutive points lie beyond 1 sigma on the same side of the center line."
    ),
    "rule.WE4.name": "Eight consecutive points on one side of the center line",
    "rule.WE4.text": "Eight or more consecutive points lie on the same side of the center line.",
    "rule.N1.name": "One point beyond 3 sigma",
    "rule.N1.text": (
        "A single point beyond a control limit (3 sigma) indicates a special cause."
    ),
    "rule.N2.name": "Nine consecutive points on one side of the center line",
    "rule.N2.text": "Nine or more consecutive points lie on the same side of the center line.",
    "rule.N3.name": "Six consecutive points steadily increasing or decreasing",
    "rule.N3.text": (
        "Six or more consecutive points are steadily increasing or decreasing, indicating a trend."
    ),
    "rule.N4.name": "Fourteen consecutive points alternating up and down",
    "rule.N4.text": (
        "Fourteen or more consecutive points alternate up and down, indicating "
        "over-adjustment or systematic oscillation."
    ),
    "rule.N5.name": "Two of three consecutive points beyond 2 sigma (same side)",
    "rule.N5.text": (
        "Two of three consecutive points lie beyond 2 sigma on the same side of the center line."
    ),
    "rule.N6.name": "Four of five consecutive points beyond 1 sigma (same side)",
    "rule.N6.text": (
        "Four of five consecutive points lie beyond 1 sigma on the same side of the center line."
    ),
    "rule.N7.name": "Fifteen consecutive points within 1 sigma of the center line",
    "rule.N7.text": (
        "Fifteen or more consecutive points lie within 1 sigma of the center line, "
        "suggesting stratification or control limits that are too wide."
    ),
    "rule.N8.name": "Eight consecutive points with none within 1 sigma",
    "rule.N8.text": (
        "Eight or more consecutive points lie outside 1 sigma on both sides of the "
        "center line with none in Zone C, suggesting a mixture of two distributions."
    ),
    # A rule violation's row, rebuilt from its fields (other languages; English
    # shows the rule layer's own explanation)
    "rule.row.beyond_upper": (
        "{chart}: point {pos} ({value}) lies above the UCL ({limit}); a single point "
        "beyond a control limit indicates a special cause."
    ),
    "rule.row.beyond_lower": (
        "{chart}: point {pos} ({value}) lies below the LCL ({limit}); a single point "
        "beyond a control limit indicates a special cause."
    ),
    "rule.row.other": "{chart}: {text} Points involved: {n}.",
    # Control-chart texts (app.charts), by ChartType value
    "chart.title.xbar_r": "X-bar chart (X-bar / R)",
    "chart.title.xbar_s": "X-bar chart (X-bar / S)",
    "chart.title.r": "R chart",
    "chart.title.s": "S chart",
    "chart.title.individuals": "Individuals chart (I-MR)",
    "chart.title.moving_range": "Moving range chart (I-MR)",
    "chart.x.subgroup": "Subgroup",
    "chart.x.observation": "Observation",
    "chart.y.xbar_r": "Subgroup mean",
    "chart.y.xbar_s": "Subgroup mean",
    "chart.y.r": "Subgroup range",
    "chart.y.s": "Subgroup std dev",
    "chart.y.individuals": "Individual value",
    "chart.y.moving_range": "Moving range",
    "chart.legend.in_control": "In-control observation",
    "chart.legend.beyond": "Beyond control limit",
    "chart.legend.rule": "Rule violation",
    # Exclusion notes (app.services.reporting); reasons as app.data.validation writes them
    "note.row": "Row {row}: {reason}",
    "note.reason.missing": "Blank or missing value.",
    "note.reason.non_numeric": "Could not be parsed as a number: {raw}.",
    "note.reason.non_finite": "Value is infinite (not a valid measurement).",
    "note.dropped_subgroup": "Rows {first}-{last}: subgroup excluded because it was incomplete.",
    # Reliability warnings (app.capability.guards), by ReliabilityWarning.code.
    # The English text is the guard's own message; it is the pattern that
    # app.i18n.source_text reads the numbers from.
    "warn.small_sample": (
        "Only {n} observations (< {min_n}). Capability indices have "
        "wide sampling variability at this sample size; treat them "
        "as indicative, not definitive."
    ),
    "warn.few_subgroups": (
        "Only {n} subgroups (< {min_n}). Too few rational subgroups to "
        "trust the within-subgroup sigma estimate or the stability "
        "picture."
    ),
    "warn.zero_variation": (
        "Zero observed variation: capability indices are reported as "
        "+inf. This is almost always a measurement-resolution or "
        "data-entry artifact rather than a real process; verify the "
        "gauge and data."
    ),
    "warn.non_normal": (
        "Normality is rejected. Cp/Cpk/Pp/Ppk-to-PPM translation and "
        "the Cpk confidence interval assume a normal distribution; "
        "their probability interpretation is unreliable here. "
        "Use the 'Capability, non-normal' page (percentile method "
        "on a fitted distribution, or Box-Cox) for Pp/Ppk and PPM "
        "that do not assume normality."
    ),
    "warn.stability_not_verified": (
        "Process stability has not been verified (SPC control rules "
        "have not been evaluated). Capability indices are only "
        "trustworthy for a statistically stable process; confirm "
        "stability before quoting these numbers."
    ),
    "warn.unstable_process": (
        "The process is statistically UNSTABLE: SPC control rules "
        "detected out-of-control signals{detail}. Capability/"
        "performance indices assume a stable, predictable process, "
        "so these numbers do NOT establish that the process is "
        "capable — a high Cpk on an unstable process is not "
        "trustworthy. The indices are reported unchanged; investigate "
        "and remove the special causes, then re-assess capability."
    ),
    "warn.detail": " ({items})",
    "warn.detail.location": "location chart: {rules}",
    "warn.detail.dispersion": "dispersion chart: {rules}",
    "warn.detail.rules": "rules: {rules}",
    # Free texts of the capability layer without a code (app.capability):
    # Cpk confidence-interval caveats and the normality note.
    "src.ci.small_sample": (
        "Small sample (N={n} < 30): this asymptotic interval is only a "
        "rough approximation and may be too narrow."
    ),
    "src.ci.within_dof": (
        "Cpk uses a within-subgroup sigma estimator, so the effective "
        "degrees of freedom differ from N-1; this interval is a "
        "first-order approximation only."
    ),
    "src.ci.non_normal": (
        "Normality is rejected for these data; the normal-theory "
        "interval is not valid and must not be read as exact."
    ),
    "src.ci.unstable": (
        "Process stability is not confirmed; the interval assumes a "
        "stable, in-control process."
    ),
    "src.norm.too_few": "Too few observations (n < 3) to test normality.",
    "src.norm.zero_variance": "Zero variance: normality is undefined/untestable.",
    "src.norm.failed": "Shapiro-Wilk failed: {error}.",
    "src.norm.rejects": (
        "Shapiro-Wilk rejects normality (p={p} < {alpha}); "
        "capability-to-PPM translation and the Cpk CI assume normality and "
        "should be treated as unreliable."
    ),
    "src.norm.not_rejected": "Shapiro-Wilk does not reject normality (p={p}).",
    # Command line (app.cli): progress and result lines
    "cli.progress.one": "Analysing {k} characteristic and writing the report…",
    "cli.progress.many": "Analysing {k} characteristics and writing the report…",
    "cli.report": "Report:  {path}",
    "cli.summary": "Summary: {path}",
    "cli.more_warnings": "… and {more} more; see the report.",
    "cli.more_warnings.partly": (
        "… and {more} more not shown here; {not_in_report} of them are not in the report either."
    ),
    "cli.nothing": "Nothing could be analysed.",
    "cli.failed": (
        "{failed} of {total} characteristic(s) could not be analysed; "
        "the report lists the reasons."
    ),
}
