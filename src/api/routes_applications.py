"""
Application submission and management endpoints.
"""
import uuid
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.application import Application, ApplicationStatus, ApplicationType
from src.storage.db import get_db
from src.storage.repositories import ApplicationRepository
from src.tools.risk_scoring import build_kyc_review_schedule
from src.utils.ids import generate_reference

router = APIRouter(prefix="/applications", tags=["Applications"])


# ── Request / Response schemas ────────────────────────────────────────────────

class SubmitApplicationRequest(BaseModel):
    application_type: ApplicationType
    applicant_data: dict = Field(..., description="Structured applicant data (retail or SME/corporate)")
    submitted_by: Optional[str] = None


class ApplicationResponse(BaseModel):
    id: UUID
    reference: str
    application_type: str
    status: str
    submitted_by: Optional[str]
    created_at: str

    class Config:
        from_attributes = True


class ApplicationDetailResponse(ApplicationResponse):
    applicant_data: dict
    documents: List[dict] = []
    decision: Optional[dict] = None


def _decision_with_schedule(decision) -> dict:
    schedule = build_kyc_review_schedule(decision.created_at, decision.risk_score)
    return {
        "outcome": decision.outcome.value,
        "confidence_score": decision.confidence_score,
        "risk_score": decision.risk_score,
        "risk_band": schedule["risk_band"],
        "kyc_review_period_years": schedule["kyc_review_period_years"],
        "next_kyc_review_due": schedule["next_kyc_review_due"],
        "next_kyc_review_due_display": schedule["next_kyc_review_due_display"],
        "kyc_review_time_remaining": schedule["kyc_review_time_remaining"],
        "human_review_required": decision.human_review_required,
        "sanctions_hit": decision.sanctions_hit,
        "pep_hit": decision.pep_hit,
        "adverse_media_hit": decision.adverse_media_hit,
        "reasons": decision.reasons,
        "triggered_rules": decision.triggered_rules,
        "evidence_references": decision.evidence_references,
        "missing_documents": decision.missing_documents,
        "ai_summary": decision.ai_summary,
        "overridden": decision.overridden,
        "override_outcome": decision.override_outcome.value if decision.override_outcome else None,
        "override_reason": decision.override_reason,
        "override_actor": decision.override_actor,
        "created_at": decision.created_at.isoformat(),
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("", status_code=status.HTTP_201_CREATED, response_model=ApplicationResponse)
async def submit_application(
    body: SubmitApplicationRequest,
    db: AsyncSession = Depends(get_db),
):
    """Submit a new KYC onboarding application."""
    repo = ApplicationRepository(db)

    application = Application(
        id=str(uuid.uuid4()),
        reference=generate_reference(),
        application_type=body.application_type,
        status=ApplicationStatus.PENDING,
        applicant_data=body.applicant_data,
        submitted_by=body.submitted_by,
    )
    application = await repo.create(application)

    return ApplicationResponse(
        id=application.id,
        reference=application.reference,
        application_type=application.application_type.value,
        status=application.status.value,
        submitted_by=application.submitted_by,
        created_at=application.created_at.isoformat(),
    )


@router.get("", response_model=List[ApplicationResponse])
async def list_applications(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List all applications."""
    repo = ApplicationRepository(db)
    apps = await repo.list_all(limit=limit, offset=offset)
    return [
        ApplicationResponse(
            id=a.id,
            reference=a.reference,
            application_type=a.application_type.value,
            status=a.status.value,
            submitted_by=a.submitted_by,
            created_at=a.created_at.isoformat(),
        )
        for a in apps
    ]


@router.get("/{application_id}", response_model=ApplicationDetailResponse)
async def get_application(
    application_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get full application details including documents and decision."""
    repo = ApplicationRepository(db)
    application = await repo.get_by_id(application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    docs = [
        {
            "id": str(d.id),
            "document_type": d.document_type.value,
            "filename": d.filename,
            "status": d.status.value,
            "extraction_confidence": d.extraction_confidence,
        }
        for d in application.documents
    ]

    decision_data = None
    if application.decision:
        decision_data = _decision_with_schedule(application.decision)

    return ApplicationDetailResponse(
        id=application.id,
        reference=application.reference,
        application_type=application.application_type.value,
        status=application.status.value,
        submitted_by=application.submitted_by,
        created_at=application.created_at.isoformat(),
        applicant_data=application.applicant_data,
        documents=docs,
        decision=decision_data,
    )


@router.post("/{application_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def run_workflow(
    application_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Trigger the KYC workflow for an application."""
    from src.workflows.onboarding_workflow import run_onboarding_workflow

    repo = ApplicationRepository(db)
    application = await repo.get_by_id(application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status not in (ApplicationStatus.PENDING, ApplicationStatus.INCOMPLETE):
        raise HTTPException(
            status_code=409,
            detail=f"Application is in status '{application.status.value}' and cannot be re-run",
        )

    decision = await run_onboarding_workflow(application_id, db)

    return {
        "message": "Workflow completed",
        "application_id": str(application_id),
        **_decision_with_schedule(decision),
    }


@router.get("/{application_id}/decision")
async def get_decision(
    application_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get the decision for an application."""
    from src.storage.repositories import DecisionRepository

    repo = DecisionRepository(db)
    decision = await repo.get_by_application(application_id)
    if not decision:
        raise HTTPException(status_code=404, detail="No decision found for this application")

    return {
        "application_id": str(application_id),
        **_decision_with_schedule(decision),
    }
