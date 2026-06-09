"""
Final recommendation builder.
Combines rule results, risk score, and confidence into a decision outcome.
The LLM is NOT involved in this logic — it is purely deterministic.
"""
from typing import List

from src.models.decision import DecisionOutcome
from src.policies.rules import RuleResult
from src.policies.thresholds import get_confidence_threshold, get_risk_high_threshold
from src.tools.risk_scoring import determine_risk_band


def build_recommendation(
    rule_results: List[RuleResult],
    risk_score: int,
    confidence_score: float,
    missing_documents: List[str],
) -> dict:
    """
    Produce a final recommendation based on deterministic rule evaluation.

    Returns:
        dict with keys: outcome, human_review_required, reasons, triggered_rules
    """
    triggered = [r for r in rule_results if r.triggered]
    reasons = []
    human_review_required = False
    outcome = DecisionOutcome.APPROVE

    # Hard block: missing critical documents
    if missing_documents:
        outcome = DecisionOutcome.REVIEW
        human_review_required = True
        missing_str = ", ".join(missing_documents)
        reasons.append(f"Missing required documents: {missing_str}")

    # Hard block: sanctions hit
    sanctions_rule = next((r for r in triggered if "SANCTIONS" in r.rule_id), None)
    if sanctions_rule:
        outcome = DecisionOutcome.REVIEW
        human_review_required = True
        reasons.append("Sanctions list match — mandatory human review required")

    # PEP hit
    pep_rule = next((r for r in triggered if "PEP" in r.rule_id), None)
    if pep_rule:
        if outcome != DecisionOutcome.REVIEW:
            outcome = DecisionOutcome.REVIEW
        human_review_required = True
        reasons.append("PEP match — enhanced due diligence required")

    # High risk score
    if risk_score >= get_risk_high_threshold():
        if outcome == DecisionOutcome.APPROVE:
            outcome = DecisionOutcome.REVIEW
        human_review_required = True
        reasons.append(f"{determine_risk_band(risk_score)} risk score: {risk_score}/100")

    # Low confidence
    if confidence_score < get_confidence_threshold():
        if outcome == DecisionOutcome.APPROVE:
            outcome = DecisionOutcome.REVIEW
        human_review_required = True
        reasons.append(f"Confidence {confidence_score:.2f} below threshold {get_confidence_threshold():.2f}")

    # Other triggered rules requiring review
    for rule in triggered:
        if rule.requires_review and rule.rule_id not in (
            getattr(sanctions_rule, "rule_id", ""),
            getattr(pep_rule, "rule_id", ""),
        ):
            if outcome == DecisionOutcome.APPROVE:
                outcome = DecisionOutcome.REVIEW
            human_review_required = True
            reasons.append(rule.description)

    if not reasons:
        reasons.append("All checks passed — no adverse findings")

    # Deduplicate reasons while preserving order
    seen = set()
    unique_reasons = []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            unique_reasons.append(r)

    return {
        "outcome": outcome,
        "human_review_required": human_review_required,
        "reasons": unique_reasons,
        "triggered_rules": [r.rule_id for r in triggered],
    }
