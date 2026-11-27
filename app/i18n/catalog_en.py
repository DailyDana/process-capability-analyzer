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
}
