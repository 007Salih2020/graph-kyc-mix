"""
Decision agent node implementations for the KYC LangGraph workflow.
Each node is a pure function that receives and returns KYCState.
"""
import asyncio
from typing import Any

import structlog

from src.agents.kyc_graph import KYCState
from src.tools.adverse_media import check_adverse_media
from src.tools.address_validation import validate_address
from src.tools.company_registry import assess_ownership_complexity, lookup_company
from src.tools.completeness import check_completeness
from src.tools.document_intelligence import (
    analyse_document,
    validate_document_against_application,
)
from src.tools.pep import check_pep
from src.tools.regulatory_checks import (
    assess_crs_relevance,
    assess_fatca_relevance,
    assess_fatf_exposure,
    collect_country_exposures,
)
from src.tools.recommendation import build_recommendation
from src.tools.risk_scoring import (
    calculate_confidence_score,
    calculate_risk_factor_scores,
    calculate_risk_score,
    determine_risk_band,
)
from src.tools.sanctions import check_sanctions
from src.policies.rules import (
    evaluate_address_validation,
    evaluate_adverse_media,
    evaluate_account_purpose,
    evaluate_confidence_threshold,
    evaluate_corporate_complexity,
    evaluate_crs_documentation,
    evaluate_delivery_channel,
    evaluate_document_completeness,
    evaluate_document_mismatch,
    evaluate_fatca_documentation,
    evaluate_fatf_exposure,
    evaluate_high_risk_jurisdiction,
    evaluate_pep,
    evaluate_sanctions,
    RuleResult,
)

logger = structlog.get_logger(__name__)

HIGH_RISK_COUNTRIES = [
    "AF", "BY", "CF", "CD", "CU", "ER", "ET", "GN", "GW", "HT",
    "IR", "IQ", "KP", "LB", "LY", "ML", "MM", "NI", "RU", "SO",
    "SS", "SD", "SY", "VE", "YE", "ZW",
]


def node_check_completeness(state: KYCState) -> KYCState:
    """Check that all required documents are present."""
    doc_types = [d.get("document_type", "") for d in state.get("documents", [])]
    result = check_completeness(state["application_type"], doc_types)
    logger.info("completeness_check", missing=result["missing"])
    return {**state, "missing_documents": result["missing"]}


def node_check_sanctions(state: KYCState) -> KYCState:
    """Run sanctions screening."""
    data = state["applicant_data"]
    name = _get_full_name(data)
    result = check_sanctions(name, data.get("date_of_birth"))
    logger.info("sanctions_check", hit=result["hit"])
    return {**state, "sanctions_result": result}


def node_check_pep(state: KYCState) -> KYCState:
    """Run PEP screening."""
    data = state["applicant_data"]
    name = _get_full_name(data)
    result = check_pep(name, data.get("nationality"), applicant_data=data)
    logger.info("pep_check", hit=result["hit"])
    return {**state, "pep_result": result}


def node_check_fatf(state: KYCState) -> KYCState:
    """Check applicant-linked countries against FATF public lists."""
    data = state["applicant_data"]
    result = assess_fatf_exposure(data)
    logger.info(
        "fatf_check",
        hit=result["hit"],
        checked=result.get("checked_countries", []),
    )
    return {**state, "fatf_result": result}


def node_check_fatca(state: KYCState) -> KYCState:
    """Assess operational FATCA relevance from declared indicia."""
    result = assess_fatca_relevance(state["applicant_data"])
    logger.info("fatca_check", status=result["status"], relevant=result["relevant"])
    return {**state, "fatca_result": result}


def node_check_crs(state: KYCState) -> KYCState:
    """Assess operational CRS relevance from declared tax residencies."""
    result = assess_crs_relevance(state["applicant_data"])
    logger.info("crs_check", status=result["status"], relevant=result["relevant"])
    return {**state, "crs_result": result}


def node_check_adverse_media(state: KYCState) -> KYCState:
    """Run adverse media screening."""
    data = state["applicant_data"]
    name = _get_full_name(data)
    result = check_adverse_media(name)
    logger.info("adverse_media_check", risk_level=result["risk_level"])
    return {**state, "adverse_media_result": result}


def node_check_address(state: KYCState) -> KYCState:
    """Validate address."""
    data = state["applicant_data"]
    postcode = data.get("postcode") or data.get("business_postcode", "")
    address = (
        data.get("address")
        or data.get("residential_address")
        or data.get("business_address", "")
    )
    result = validate_address(postcode, address)
    logger.info("address_check", valid=result["valid"])
    return {**state, "address_result": result}


def node_check_company_registry(state: KYCState) -> KYCState:
    """Look up company registry for SME/corporate applications."""
    if state["application_type"] == "retail":
        return {**state, "company_registry_result": None}

    data = state["applicant_data"]
    reg_number = data.get("registration_number", "")
    country = data.get("country_of_incorporation", "")
    result = lookup_company(reg_number, country)
    logger.info("company_registry_check", found=result["found"])
    return {**state, "company_registry_result": result}


def node_analyse_documents(state: KYCState) -> KYCState:
    """Analyse uploaded documents and validate against application data."""
    analysis_results = []
    all_mismatches = []

    for doc in state.get("documents", []):
        doc_type = doc.get("document_type", "other")
        filename = doc.get("filename", "")
        file_content = doc.get("file_content")  # bytes or None

        analysis = analyse_document(doc_type, file_content, filename)
        mismatches = validate_document_against_application(
            analysis["fields"], state["applicant_data"], doc_type
        )
        analysis["mismatches"] = mismatches
        analysis["document_type"] = doc_type
        analysis_results.append(analysis)
        all_mismatches.extend(mismatches)

    logger.info("document_analysis", count=len(analysis_results), mismatches=all_mismatches)
    return {**state, "document_analysis_results": analysis_results, "mismatch_fields": all_mismatches}


def node_evaluate_rules(state: KYCState) -> KYCState:
    """Evaluate all deterministic business rules and compute scores."""
    data = state["applicant_data"]
    rule_results: list[RuleResult] = []

    # Sanctions
    sanctions = state.get("sanctions_result") or {}
    rule_results.append(evaluate_sanctions(
        sanctions.get("hit", False),
        sanctions.get("notes", ""),
    ))

    # PEP
    pep = state.get("pep_result") or {}
    rule_results.append(evaluate_pep(
        pep.get("hit", False),
        pep.get("notes", ""),
    ))

    # FATF public lists
    fatf = state.get("fatf_result") or {}
    rule_results.append(evaluate_fatf_exposure(fatf))

    # FATCA / CRS tax reporting checks
    fatca = state.get("fatca_result") or {}
    rule_results.append(evaluate_fatca_documentation(fatca))

    crs = state.get("crs_result") or {}
    rule_results.append(evaluate_crs_documentation(crs))

    # Adverse media
    media = state.get("adverse_media_result") or {}
    rule_results.append(evaluate_adverse_media(media.get("risk_level", "none")))

    # Product / service purpose
    rule_results.append(evaluate_account_purpose(data.get("purpose_of_account", "")))

    # Delivery channel
    rule_results.append(evaluate_delivery_channel(data.get("onboarding_channel", "")))

    # Document completeness
    doc_types = [d.get("document_type", "") for d in state.get("documents", [])]
    rule_results.append(evaluate_document_completeness(state["application_type"], doc_types))

    # Document mismatch
    rule_results.append(evaluate_document_mismatch(state.get("mismatch_fields", [])))

    # Address validation
    addr = state.get("address_result") or {}
    rule_results.append(evaluate_address_validation(addr.get("valid", True), addr.get("notes", "")))

    # Corporate complexity
    if state["application_type"] in ("sme", "corporate"):
        owners = data.get("beneficial_owners", [])
        complexity = assess_ownership_complexity(owners)
        rule_results.append(evaluate_corporate_complexity(complexity))

    # Jurisdiction
    jurisdictions = collect_country_exposures(data)
    if jurisdictions:
        rule_results.append(evaluate_high_risk_jurisdiction(jurisdictions, HIGH_RISK_COUNTRIES))

    # Compute scores
    risk_score = calculate_risk_score(rule_results)
    risk_factor_scores = calculate_risk_factor_scores(rule_results)

    # Average document extraction confidence
    doc_analyses = state.get("document_analysis_results", [])
    avg_doc_confidence = (
        sum(d.get("confidence", 1.0) for d in doc_analyses) / len(doc_analyses)
        if doc_analyses else 1.0
    )
    confidence_score = calculate_confidence_score(rule_results, avg_doc_confidence)

    # Confidence threshold rule
    rule_results.append(evaluate_confidence_threshold(confidence_score))

    risk_band = determine_risk_band(risk_score)

    # Build recommendation
    rec = build_recommendation(
        rule_results, risk_score, confidence_score, state.get("missing_documents", [])
    )

    # Build evidence references
    evidence = [r.evidence for r in rule_results if r.triggered and r.evidence]
    for screening_result in (
        fatf.get("notes", ""),
        fatca.get("notes", ""),
        crs.get("notes", ""),
    ):
        if screening_result and screening_result not in evidence:
            evidence.append(screening_result)
    if state["application_type"] in ("sme", "corporate"):
        enterprise_size = data.get("enterprise_size_classification")
        annual_turnover_eur = data.get("annual_turnover_eur")
        employee_count = data.get("employee_count")
        if enterprise_size:
            evidence.append(
                "Enterprise size profile — "
                f"classification: {enterprise_size}, "
                f"employees: {employee_count}, "
                f"annual turnover EUR: {annual_turnover_eur}"
            )
        if data.get("trade_registry_record"):
            evidence.append(f"Trade registry record declared: {data['trade_registry_record']}")
        responsible_manager = data.get("responsible_manager") or {}
        if responsible_manager.get("name"):
            title = responsible_manager.get("title")
            evidence.append(
                "Responsible manager declared: "
                f"{responsible_manager['name']}"
                + (f" ({title})" if title else "")
            )
        shareholders = data.get("shareholders") or data.get("beneficial_owners", [])
        if shareholders:
            evidence.append(f"Shareholder declarations provided: {len(shareholders)}")
        signatories = data.get("authorized_signatories", [])
        if signatories:
            evidence.append(f"Authorized signatory declarations provided: {len(signatories)}")
    evidence.append(
        "Risk-factor breakdown — "
        f"customer: {risk_factor_scores.get('customer', 0)}, "
        f"geographic: {risk_factor_scores.get('geographic', 0)}, "
        f"product/service: {risk_factor_scores.get('product_service', 0)}, "
        f"delivery channel: {risk_factor_scores.get('delivery_channel', 0)}"
    )

    # Serialise rule results for state (TypedDict requires plain dicts)
    serialised_rules = [
        {
            "rule_id": r.rule_id,
            "triggered": r.triggered,
            "description": r.description,
            "category": r.category,
            "risk_delta": r.risk_delta,
            "requires_review": r.requires_review,
        }
        for r in rule_results
    ]

    return {
        **state,
        "rule_results": serialised_rules,
        "risk_score": risk_score,
        "confidence_score": confidence_score,
        "risk_band": risk_band,
        "outcome": rec["outcome"],
        "human_review_required": rec["human_review_required"],
        "reasons": rec["reasons"],
        "triggered_rules": rec["triggered_rules"],
        "evidence_references": evidence,
    }


async def node_summarise_async(state: KYCState) -> KYCState:
    """Generate AI-assisted plain-English summary (async)."""
    from src.agents.summarizer_agent import generate_case_summary

    sanctions = state.get("sanctions_result") or {}
    pep = state.get("pep_result") or {}

    summary = await generate_case_summary(
        application_type=state["application_type"],
        risk_score=state.get("risk_score", 0),
        confidence_score=state.get("confidence_score", 1.0),
        outcome=state.get("outcome", "REVIEW"),
        reasons=state.get("reasons", []),
        triggered_rules=state.get("triggered_rules", []),
        sanctions_hit=sanctions.get("hit", False),
        pep_hit=pep.get("hit", False),
    )
    return {**state, "ai_summary": summary}


def node_summarise(state: KYCState) -> KYCState:
    """Sync wrapper for the async summarise node."""
    try:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, node_summarise_async(state)).result()
    except Exception as e:
        logger.warning("summarise_node_failed", error=str(e))
        return {**state, "ai_summary": "Summary unavailable."}


def node_finalise_decision(state: KYCState) -> KYCState:
    """Final node — state is complete, no further transformation needed."""
    logger.info(
        "decision_finalised",
        outcome=state.get("outcome"),
        risk_score=state.get("risk_score"),
        confidence=state.get("confidence_score"),
        human_review=state.get("human_review_required"),
    )
    return state


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_full_name(data: dict) -> str:
    """Extract full name from applicant data regardless of structure."""
    if "full_name" in data:
        return data["full_name"]
    if "company_legal_name" in data:
        return data["company_legal_name"]
    first = data.get("first_name", "")
    last = data.get("last_name", "")
    return f"{first} {last}".strip()
