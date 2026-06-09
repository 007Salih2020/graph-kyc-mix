"""
KYC LangGraph workflow graph definition.
Models the KYC onboarding process as a stateful directed graph.
Each node is a deterministic step; the LLM is only invoked in the summarise node.
"""
from typing import Annotated, Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph


class KYCState(TypedDict):
    """Shared state passed between graph nodes."""
    application_id: str
    application_type: str
    applicant_data: dict
    documents: List[dict]

    # Screening results
    sanctions_result: Optional[dict]
    pep_result: Optional[dict]
    fatf_result: Optional[dict]
    fatca_result: Optional[dict]
    crs_result: Optional[dict]
    adverse_media_result: Optional[dict]
    address_result: Optional[dict]
    company_registry_result: Optional[dict]
    document_analysis_results: List[dict]

    # Rule evaluation
    rule_results: List[dict]
    missing_documents: List[str]
    mismatch_fields: List[str]

    # Scores
    risk_score: int
    confidence_score: float
    risk_band: str

    # Decision
    outcome: str
    human_review_required: bool
    reasons: List[str]
    triggered_rules: List[str]
    evidence_references: List[str]

    # AI summary (assistive)
    ai_summary: str

    # Errors
    errors: List[str]


def build_kyc_graph():
    """Build and compile the KYC LangGraph workflow."""
    from src.agents.decision_agent import (
        node_analyse_documents,
        node_check_adverse_media,
        node_check_address,
        node_check_company_registry,
        node_check_completeness,
        node_check_crs,
        node_check_fatca,
        node_check_fatf,
        node_check_pep,
        node_check_sanctions,
        node_evaluate_rules,
        node_finalise_decision,
        node_summarise,
    )

    graph = StateGraph(KYCState)

    # Add nodes
    graph.add_node("check_completeness", node_check_completeness)
    graph.add_node("check_sanctions", node_check_sanctions)
    graph.add_node("check_pep", node_check_pep)
    graph.add_node("check_fatf", node_check_fatf)
    graph.add_node("check_fatca", node_check_fatca)
    graph.add_node("check_crs", node_check_crs)
    graph.add_node("check_adverse_media", node_check_adverse_media)
    graph.add_node("check_address", node_check_address)
    graph.add_node("check_company_registry", node_check_company_registry)
    graph.add_node("analyse_documents", node_analyse_documents)
    graph.add_node("evaluate_rules", node_evaluate_rules)
    graph.add_node("summarise", node_summarise)
    graph.add_node("finalise_decision", node_finalise_decision)

    # Define edges (sequential pipeline)
    graph.set_entry_point("check_completeness")
    graph.add_edge("check_completeness", "check_sanctions")
    graph.add_edge("check_sanctions", "check_pep")
    graph.add_edge("check_pep", "check_fatf")
    graph.add_edge("check_fatf", "check_fatca")
    graph.add_edge("check_fatca", "check_crs")
    graph.add_edge("check_crs", "check_adverse_media")
    graph.add_edge("check_adverse_media", "check_address")
    graph.add_edge("check_address", "check_company_registry")
    graph.add_edge("check_company_registry", "analyse_documents")
    graph.add_edge("analyse_documents", "evaluate_rules")
    graph.add_edge("evaluate_rules", "summarise")
    graph.add_edge("summarise", "finalise_decision")
    graph.add_edge("finalise_decision", END)

    return graph.compile()
