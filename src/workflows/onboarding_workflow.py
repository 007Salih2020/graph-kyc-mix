"""
Onboarding workflow orchestrator.
Runs the KYC LangGraph, persists results, and manages the review queue.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import structlog

from src.agents.kyc_graph import KYCState, build_kyc_graph
from src.audit.logger import AuditLogger
from src.models.application import Application, ApplicationStatus, Document
from src.models.decision import Decision, DecisionOutcome
from src.models.review import Review, ReviewStatus
from src.storage.repositories import (
    ApplicationRepository,
    DecisionRepository,
    DocumentRepository,
    ReviewRepository,
)
from src.tools.notifications import notify_review_required

logger = structlog.get_logger(__name__)


async def run_onboarding_workflow(
    application_id,
    session,
    actor: str = "system",
) -> Decision:
    """
    Execute the full KYC onboarding workflow for an application.

    1. Load application and documents from DB
    2. Run the LangGraph KYC pipeline
    3. Persist decision
    4. Route to review queue if required
    5. Write audit trail
    6. Send notifications if needed
    """
    app_repo = ApplicationRepository(session)
    doc_repo = DocumentRepository(session)
    decision_repo = DecisionRepository(session)
    review_repo = ReviewRepository(session)
    audit = AuditLogger(session)

    # Load application
    application = await app_repo.get_by_id(application_id)
    if not application:
        raise ValueError(f"Application {application_id} not found")

    await audit.log(
        event_type="workflow_started",
        application_id=application_id,
        actor=actor,
        step="start",
        notes=f"Starting KYC workflow for {application.reference}",
    )

    # Update status to processing
    application.status = ApplicationStatus.PROCESSING
    await app_repo.update(application)

    # Load documents
    documents = await doc_repo.get_by_application(application_id)
    doc_list = [
        {
            "document_type": str(doc.document_type.value),
            "filename": doc.filename,
            "extracted_fields": doc.extracted_fields or {},
        }
        for doc in documents
    ]

    # Build initial state
    initial_state: KYCState = {
        "application_id": str(application_id),
        "application_type": str(application.application_type.value),
        "applicant_data": application.applicant_data,
        "documents": doc_list,
        "sanctions_result": None,
        "pep_result": None,
        "fatf_result": None,
        "fatca_result": None,
        "crs_result": None,
        "adverse_media_result": None,
        "address_result": None,
        "company_registry_result": None,
        "document_analysis_results": [],
        "rule_results": [],
        "missing_documents": [],
        "mismatch_fields": [],
        "risk_score": 0,
        "confidence_score": 1.0,
        "risk_band": "LOW",
        "outcome": "REVIEW",
        "human_review_required": False,
        "reasons": [],
        "triggered_rules": [],
        "evidence_references": [],
        "ai_summary": "",
        "errors": [],
    }

    # Run the graph
    graph = build_kyc_graph()
    try:
        final_state = graph.invoke(initial_state)
    except Exception as e:
        logger.error("workflow_graph_error", error=str(e), application_id=str(application_id))
        await audit.log(
            event_type="workflow_error",
            application_id=application_id,
            actor=actor,
            notes=f"Graph execution error: {str(e)}",
        )
        raise

    # Log each triggered rule
    for rule in final_state.get("rule_results", []):
        if rule.get("triggered"):
            await audit.log(
                event_type="rule_triggered",
                application_id=application_id,
                actor="rules_engine",
                step=rule["rule_id"],
                notes=rule["description"],
                risk_score=final_state.get("risk_score"),
                confidence=final_state.get("confidence_score"),
            )

    # Persist decision
    outcome_str = final_state.get("outcome", "REVIEW")
    if isinstance(outcome_str, DecisionOutcome):
        outcome_enum = outcome_str
    else:
        outcome_enum = DecisionOutcome(outcome_str)

    sanctions_hit = (final_state.get("sanctions_result") or {}).get("hit", False)
    pep_hit = (final_state.get("pep_result") or {}).get("hit", False)
    adverse_hit = (final_state.get("adverse_media_result") or {}).get("risk_level", "none") != "none"

    decision = Decision(
        application_id=application_id,
        outcome=outcome_enum,
        confidence_score=final_state.get("confidence_score", 0.0),
        risk_score=final_state.get("risk_score", 0),
        reasons=final_state.get("reasons", []),
        triggered_rules=final_state.get("triggered_rules", []),
        evidence_references=final_state.get("evidence_references", []),
        missing_documents=final_state.get("missing_documents", []),
        human_review_required=final_state.get("human_review_required", False),
        sanctions_hit=sanctions_hit,
        pep_hit=pep_hit,
        adverse_media_hit=adverse_hit,
        ai_summary=final_state.get("ai_summary", ""),
    )
    decision = await decision_repo.create(decision)

    await audit.log(
        event_type="decision_created",
        application_id=application_id,
        actor=actor,
        step="decision",
        payload={"outcome": outcome_enum.value, "risk_score": decision.risk_score},
        notes=f"Decision: {outcome_enum.value}",
        risk_score=decision.risk_score,
        confidence=decision.confidence_score,
    )

    # Update application status
    status_map = {
        DecisionOutcome.APPROVE: ApplicationStatus.APPROVED,
        DecisionOutcome.REJECT: ApplicationStatus.REJECTED,
        DecisionOutcome.REVIEW: ApplicationStatus.REVIEW,
    }
    application.status = status_map.get(outcome_enum, ApplicationStatus.REVIEW)
    await app_repo.update(application)

    # Route to review queue if required
    if final_state.get("human_review_required"):
        routing_reason = "; ".join(final_state.get("reasons", [])[:3])
        review = Review(
            application_id=application_id,
            status=ReviewStatus.PENDING,
            routing_reason=routing_reason,
        )
        await review_repo.create(review)

        await audit.log(
            event_type="routed_to_review",
            application_id=application_id,
            actor=actor,
            step="review_queue",
            notes=f"Routed to human review: {routing_reason}",
        )

        # Send notification (fire and forget)
        try:
            await notify_review_required(
                application.reference,
                routing_reason,
                decision.risk_score,
            )
        except Exception:
            pass

    await audit.log(
        event_type="workflow_completed",
        application_id=application_id,
        actor=actor,
        step="end",
        notes="Workflow completed successfully",
        risk_score=decision.risk_score,
        confidence=decision.confidence_score,
    )

    return decision
