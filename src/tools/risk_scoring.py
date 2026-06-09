"""
Risk scoring engine.
Aggregates rule results into a final risk score and confidence score.
"""
from datetime import date, datetime, timezone
from typing import List

from dateutil.relativedelta import relativedelta

from src.policies.rules import RuleResult
from src.policies.thresholds import CONFIDENCE_PENALTIES, RISK_FACTOR_CATEGORIES


def calculate_risk_score(rule_results: List[RuleResult]) -> int:
    """
    Sum risk deltas from all triggered rules.
    Capped at 100.
    """
    total = sum(r.risk_delta for r in rule_results if r.triggered)
    return min(total, 100)


def calculate_risk_factor_scores(rule_results: List[RuleResult]) -> dict[str, int]:
    """Return the risk score contribution by EBA-style risk-factor category."""
    scores = {category: 0 for category in RISK_FACTOR_CATEGORIES}
    for rule in rule_results:
        if not rule.triggered or rule.risk_delta <= 0:
            continue
        category = getattr(rule, "category", "customer")
        if category not in scores:
            scores[category] = 0
        scores[category] += rule.risk_delta
    return scores


def calculate_confidence_score(
    rule_results: List[RuleResult],
    document_extraction_confidence: float = 1.0,
) -> float:
    """
    Start from 1.0 and apply penalties.
    Minimum confidence is 0.0.
    """
    confidence = min(document_extraction_confidence, 1.0)

    for rule in rule_results:
        if rule.triggered and rule.confidence_penalty > 0:
            confidence -= rule.confidence_penalty

    return max(round(confidence, 2), 0.0)


def determine_risk_band(risk_score: int) -> str:
    """Return LOW / MEDIUM / HIGH / VERY_HIGH based on score."""
    from src.policies.thresholds import (
        get_risk_high_threshold,
        get_risk_medium_threshold,
        get_risk_very_high_threshold,
    )

    if risk_score >= get_risk_very_high_threshold():
        return "VERY_HIGH"
    if risk_score >= get_risk_high_threshold():
        return "HIGH"
    if risk_score >= get_risk_medium_threshold():
        return "MEDIUM"
    return "LOW"


def determine_kyc_review_period_years(risk_band: str) -> int:
    """Return the KYC refresh period in years for the given risk band."""
    normalized = (risk_band or "").upper()
    if normalized == "VERY_HIGH":
        return 1
    if normalized == "HIGH":
        return 2
    if normalized == "MEDIUM":
        return 3
    return 5


def calculate_next_kyc_review_due(reference_date: datetime, risk_band: str) -> datetime:
    """Return the next KYC review date from a reference timestamp."""
    years = determine_kyc_review_period_years(risk_band)
    return reference_date + relativedelta(years=years)


def _ensure_aware_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _humanize_date_distance(target_date: date, as_of_date: date) -> str:
    if target_date == as_of_date:
        return "bugun"

    if target_date > as_of_date:
        delta = relativedelta(target_date, as_of_date)
        suffix = "kaldi"
    else:
        delta = relativedelta(as_of_date, target_date)
        suffix = "gecikti"

    parts: list[str] = []
    if delta.years:
        parts.append(f"{delta.years} yil")
    if delta.months:
        parts.append(f"{delta.months} ay")
    if delta.days:
        parts.append(f"{delta.days} gun")

    if not parts:
        parts.append("0 gun")

    return " ".join(parts) + f" {suffix}"


def format_kyc_due_date_display(due_date: datetime) -> str:
    """Return a compact UI-safe due date string."""
    return _ensure_aware_datetime(due_date).strftime("%d.%m.%Y")


def build_kyc_review_schedule(
    reference_date: datetime,
    risk_score: int,
    as_of_date: datetime | None = None,
) -> dict[str, str | int]:
    """Build the KYC review schedule derived from the current risk score."""
    reference = _ensure_aware_datetime(reference_date)
    risk_band = determine_risk_band(risk_score)
    next_review = calculate_next_kyc_review_due(reference, risk_band)
    period_years = determine_kyc_review_period_years(risk_band)
    current = _ensure_aware_datetime(as_of_date or datetime.now(timezone.utc))
    return {
        "risk_band": risk_band,
        "kyc_review_period_years": period_years,
        "next_kyc_review_due": next_review.date().isoformat(),
        "next_kyc_review_due_display": format_kyc_due_date_display(next_review),
        "kyc_review_time_remaining": _humanize_date_distance(next_review.date(), current.date()),
    }
