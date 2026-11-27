"""Conclusion and recommendation for autocorrelated individuals data.

Positive autocorrelation (tool wear, thermal drift, slow material changes)
makes consecutive readings alike, so the average moving range understates the
process spread: the I-MR limits come out too narrow and the chart signals
without a special cause. Negative autocorrelation (over-adjustment,
alternating fixtures or streams) inflates the moving range and widens the
limits instead. Numbers are always reported; this only qualifies them.

``PRACTICAL_R1`` is an engineering rule, not a statistical constant: a
significant coefficient below it is noted, at or above it is a warning.
"""

from __future__ import annotations

from typing import Optional

from app.i18n import DEFAULT_LANG, fmt_pct, fmt_spec, t
from app.interpret.models import (
    ConclusionTopic,
    EngineeringRecommendation,
    RecommendationCategory,
    Severity,
    StatisticalConclusion,
)
from app.statistics.autocorrelation import AutocorrelationResult

__all__ = ["PRACTICAL_R1", "autocorrelation_findings"]

PRACTICAL_R1: float = 0.3


def autocorrelation_findings(
    ac: Optional[AutocorrelationResult],
    practical_r1: float = PRACTICAL_R1,
    *,
    lang: str = DEFAULT_LANG,
) -> tuple[Optional[StatisticalConclusion], Optional[EngineeringRecommendation]]:
    """``(None, None)`` unless the lag-1 autocorrelation is significant."""
    if ac is None or not ac.significant or ac.r1 is None or ac.bound is None:
        return None, None
    positive = ac.r1 > 0
    severity = Severity.WARNING if abs(ac.r1) >= practical_r1 else Severity.NOTICE
    variant = "positive" if positive else "negative"
    conclusion = StatisticalConclusion(
        code="autocorrelated_observations",
        topic=ConclusionTopic.INDEPENDENCE,
        severity=severity,
        text=t(
            f"concl.autocorrelated_observations.{variant}", lang,
            r1=fmt_spec(ac.r1, ".3f", lang),
            bound=fmt_spec(ac.bound, ".3f", lang),
            conf=fmt_pct(1 - ac.alpha, 0, lang),
            n=ac.n,
        ),
        evidence={"r1": ac.r1, "bound": ac.bound, "p_value": ac.p_value, "n": ac.n},
    )
    recommendation = EngineeringRecommendation(
        code="rec_address_autocorrelation",
        category=RecommendationCategory.ADDRESS_AUTOCORRELATION,
        severity=severity,
        text=t(f"rec.rec_address_autocorrelation.{variant}", lang),
        trigger_code="autocorrelated_observations",
    )
    return conclusion, recommendation
