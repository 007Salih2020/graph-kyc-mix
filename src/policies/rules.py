"""
Deterministic business rules for KYC decision engine.
These rules are evaluated independently of any LLM output.
The LLM is used only for summarisation and explanation — never for rule evaluation.
"""
from dataclasses import dataclass, field
from typing import Any, List

from src.policies.thresholds import (
    RISK_WEIGHTS,
    get_confidence_threshold,
    get_risk_high_threshold,
)


@dataclass
class RuleResult:
    rule_id: str
    triggered: bool
    description: str
    category: str = "customer"
    risk_delta: int = 0
    confidence_penalty: float = 0.0
    requires_review: bool = False
    requires_rejection: bool = False
    evidence: str = ""


def evaluate_sanctions(sanctions_hit: bool, match_details: str = "") -> RuleResult:
    """RULE-001: Sanctions hit triggers immediate escalation."""
    return RuleResult(
        rule_id="RULE-001-SANCTIONS",
        triggered=sanctions_hit,
        description="Applicant matched against sanctions list" if sanctions_hit else "No sanctions match",
        category="customer",
        risk_delta=RISK_WEIGHTS["sanctions_hit"] if sanctions_hit else 0,
        confidence_penalty=0.0,
        requires_review=sanctions_hit,
        requires_rejection=False,  # Requires human review, not auto-reject
        evidence=match_details,
    )


def evaluate_pep(pep_hit: bool, pep_details: str = "") -> RuleResult:
    """RULE-002: PEP hit increases risk and requires manual review."""
    return RuleResult(
        rule_id="RULE-002-PEP",
        triggered=pep_hit,
        description="Applicant identified as Politically Exposed Person" if pep_hit else "No PEP match",
        category="customer",
        risk_delta=RISK_WEIGHTS["pep_hit"] if pep_hit else 0,
        confidence_penalty=0.0,
        requires_review=pep_hit,
        evidence=pep_details,
    )


def evaluate_adverse_media(risk_level: str) -> RuleResult:
    """RULE-003: Adverse media risk assessment."""
    triggered = risk_level in ("high", "medium")
    risk_delta = RISK_WEIGHTS["adverse_media_high"] if risk_level == "high" else (
        RISK_WEIGHTS["adverse_media_medium"] if risk_level == "medium" else 0
    )
    return RuleResult(
        rule_id="RULE-003-ADVERSE-MEDIA",
        triggered=triggered,
        description=f"Adverse media risk level: {risk_level}",
        category="customer",
        risk_delta=risk_delta,
        requires_review=risk_level == "high",
        evidence=f"Adverse media screening result: {risk_level}",
    )


def evaluate_document_completeness(
    application_type: str, present_doc_types: List[str]
) -> RuleResult:
    """RULE-004: Critical documents must be present before approval."""
    from src.policies.thresholds import REQUIRED_DOCUMENTS

    required = REQUIRED_DOCUMENTS.get(application_type, [])
    missing = [doc for doc in required if doc not in present_doc_types]
    triggered = len(missing) > 0
    return RuleResult(
        rule_id="RULE-004-COMPLETENESS",
        triggered=triggered,
        description=f"Missing required documents: {', '.join(missing)}" if triggered else "All required documents present",
        category="customer",
        risk_delta=RISK_WEIGHTS["missing_critical_document"] * len(missing) if triggered else 0,
        confidence_penalty=0.10 * len(missing),
        requires_review=triggered,
        evidence=f"Missing: {', '.join(missing)}",
    )


def evaluate_document_mismatch(mismatch_fields: List[str]) -> RuleResult:
    """RULE-005: Material mismatch between application data and document data."""
    triggered = len(mismatch_fields) > 0
    return RuleResult(
        rule_id="RULE-005-DOC-MISMATCH",
        triggered=triggered,
        description=f"Data mismatch in fields: {mismatch_fields}" if triggered else "Document data consistent with application",
        category="customer",
        risk_delta=RISK_WEIGHTS["document_mismatch"] if triggered else 0,
        confidence_penalty=0.10 if triggered else 0.0,
        requires_review=triggered,
        evidence=f"Mismatched fields: {mismatch_fields}",
    )


def evaluate_address_validation(valid: bool, notes: str = "") -> RuleResult:
    """RULE-006: Address validation failure increases risk."""
    return RuleResult(
        rule_id="RULE-006-ADDRESS",
        triggered=not valid,
        description="Address validation failed" if not valid else "Address validated successfully",
        category="customer",
        risk_delta=RISK_WEIGHTS["address_validation_failed"] if not valid else 0,
        confidence_penalty=0.05 if not valid else 0.0,
        requires_review=not valid,
        evidence=notes,
    )


def evaluate_corporate_complexity(complexity_score: int) -> RuleResult:
    """RULE-007: Complex corporate ownership structures require manual review."""
    triggered = complexity_score >= 3
    return RuleResult(
        rule_id="RULE-007-CORP-COMPLEXITY",
        triggered=triggered,
        description=f"Corporate structure complexity score: {complexity_score}",
        category="customer",
        risk_delta=RISK_WEIGHTS["complex_corporate_structure"] if triggered else 0,
        requires_review=triggered,
        evidence=f"Complexity score: {complexity_score}/5",
    )


def evaluate_confidence_threshold(confidence: float) -> RuleResult:
    """RULE-008: Low confidence cases must go to human review."""
    threshold = get_confidence_threshold()
    triggered = confidence < threshold
    return RuleResult(
        rule_id="RULE-008-CONFIDENCE",
        triggered=triggered,
        description=f"Confidence {confidence:.2f} below threshold {threshold:.2f}" if triggered else f"Confidence {confidence:.2f} meets threshold",
        category="delivery_channel",
        requires_review=triggered,
        evidence=f"Confidence: {confidence:.2f}, Threshold: {threshold:.2f}",
    )


def evaluate_high_risk_jurisdiction(jurisdictions: Any, high_risk_countries: List[str]) -> RuleResult:
    """RULE-009: High-risk jurisdiction increases risk score."""
    if isinstance(jurisdictions, str):
        candidates = [jurisdictions]
    else:
        candidates = list(jurisdictions or [])

    high_risk = {country.upper() for country in high_risk_countries}
    matches = [country.upper() for country in candidates if str(country).upper() in high_risk]
    triggered = len(matches) > 0

    return RuleResult(
        rule_id="RULE-009-JURISDICTION",
        triggered=triggered,
        description=(
            f"High-risk jurisdiction(s): {', '.join(matches)}"
            if triggered else
            "No high-risk jurisdictions detected"
        ),
        category="geographic",
        risk_delta=RISK_WEIGHTS["high_risk_jurisdiction"] if triggered else 0,
        requires_review=triggered,
        evidence=f"Matched jurisdictions: {', '.join(matches)}" if triggered else "",
    )


def evaluate_fatf_exposure(fatf_result: dict) -> RuleResult:
    """RULE-010: FATF listed jurisdictions require enhanced review."""
    call_for_action = fatf_result.get("call_for_action", [])
    increased_monitoring = fatf_result.get("increased_monitoring", [])

    if call_for_action:
        matches = ", ".join(entry.get("country_code", "") for entry in call_for_action)
        return RuleResult(
            rule_id="RULE-010-FATF",
            triggered=True,
            description=f"FATF call-for-action jurisdiction match: {matches}",
            category="geographic",
            risk_delta=RISK_WEIGHTS["fatf_call_for_action"],
            requires_review=True,
            evidence=fatf_result.get("notes", ""),
        )

    if increased_monitoring:
        matches = ", ".join(entry.get("country_code", "") for entry in increased_monitoring)
        return RuleResult(
            rule_id="RULE-010-FATF",
            triggered=True,
            description=f"FATF increased-monitoring jurisdiction match: {matches}",
            category="geographic",
            risk_delta=RISK_WEIGHTS["fatf_increased_monitoring"],
            requires_review=True,
            evidence=fatf_result.get("notes", ""),
        )

    return RuleResult(
        rule_id="RULE-010-FATF",
        triggered=False,
        description="No FATF-listed jurisdiction detected",
        category="geographic",
        evidence=fatf_result.get("notes", ""),
    )


def evaluate_fatca_documentation(fatca_result: dict) -> RuleResult:
    """RULE-011: Missing FATCA documentation prevents straight-through approval."""
    triggered = bool(fatca_result.get("missing_required_form"))
    status = fatca_result.get("status", "not_relevant").replace("_", " ")
    recommended_form = fatca_result.get("recommended_form") or "none"
    return RuleResult(
        rule_id="RULE-011-FATCA",
        triggered=triggered,
        description=(
            f"FATCA documentation missing for {status}; expected {recommended_form}"
            if triggered else
            "No outstanding FATCA documentation issue"
        ),
        category="customer",
        risk_delta=RISK_WEIGHTS["fatca_missing_form"] if triggered else 0,
        requires_review=triggered,
        evidence=fatca_result.get("notes", ""),
    )


def evaluate_crs_documentation(crs_result: dict) -> RuleResult:
    """RULE-012: CRS self-certification is required when CRS relevance is detected."""
    triggered = bool(crs_result.get("missing_self_certification"))
    countries = ", ".join(crs_result.get("reportable_countries", []))
    return RuleResult(
        rule_id="RULE-012-CRS",
        triggered=triggered,
        description=(
            f"CRS self-certification missing for declared tax residency: {countries}"
            if triggered else
            "No outstanding CRS self-certification issue"
        ),
        category="customer",
        risk_delta=RISK_WEIGHTS["crs_missing_self_certification"] if triggered else 0,
        requires_review=triggered,
        evidence=crs_result.get("notes", ""),
    )


def evaluate_account_purpose(purpose_of_account: str) -> RuleResult:
    """RULE-013: Product/service risk based on the declared purpose of the account."""
    purpose = (purpose_of_account or "").strip().lower()
    elevated_purposes = {
        "family support / remittances": 10,
        "investment settlement account": 15,
        "property / rental income management": 10,
    }
    risk_delta = elevated_purposes.get(purpose, 0)
    return RuleResult(
        rule_id="RULE-013-ACCOUNT-PURPOSE",
        triggered=risk_delta > 0,
        description=(
            f"Elevated product/service risk based on purpose of account: {purpose_of_account}"
            if risk_delta > 0 else
            "Purpose of account does not indicate elevated product/service risk"
        ),
        category="product_service",
        risk_delta=risk_delta,
        requires_review=False,
        evidence=f"Purpose of account: {purpose_of_account}" if purpose_of_account else "",
    )


def evaluate_delivery_channel(channel: str) -> RuleResult:
    """RULE-014: Delivery-channel risk for non-face-to-face onboarding."""
    raw_channel = (channel or "").strip().lower()
    channel_weights = {
        "digital_non_face_to_face": 8,
        "remote_non_face_to_face": 8,
        "third_party_intermediary": 10,
        "relationship_manager_remote": 5,
    }
    risk_delta = channel_weights.get(raw_channel, 0)
    return RuleResult(
        rule_id="RULE-014-DELIVERY-CHANNEL",
        triggered=risk_delta > 0,
        description=(
            f"Elevated delivery-channel risk: {channel}"
            if risk_delta > 0 else
            "Delivery channel does not indicate elevated risk"
        ),
        category="delivery_channel",
        risk_delta=risk_delta,
        requires_review=False,
        evidence=f"Onboarding channel: {channel}" if channel else "",
    )
