"""
Human review queue endpoints.
"""
from datetime import datetime, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.application import ApplicationStatus
from src.models.decision import DecisionOutcome
from src.models.review import ReviewOutcome, ReviewStatus
from src.storage.db import get_db
from src.storage.repositories import (
    ApplicationRepository,
    AuditRepository,
    DecisionRepository,
    ReviewRepository,
)
from src.audit.logger import AuditLogger

router = APIRouter(tags=["Reviews"])


class ReviewDecisionRequest(BaseModel):
    outcome: ReviewOutcome
    reviewer_actor: str
    reviewer_note: str


@router.get("/review-queue", response_model=List[dict])
async def get_review_queue(db: AsyncSession = Depends(get_db)):
    """Get all pending review cases."""
    repo = ReviewRepository(db)
    reviews = await repo.get_pending()
    return [
        {
            "review_id": str(r.id),
            "application_id": str(r.application_id),
            "reference": r.application.reference if r.application else None,
            "routing_reason": r.routing_reason,
            "created_at": r.created_at.isoformat(),
            "status": r.status.value,
        }
        for r in reviews
    ]


@router.post("/applications/{application_id}/review", status_code=status.HTTP_200_OK)
async def submit_review(
    application_id: UUID,
    body: ReviewDecisionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Submit a human review decision for an application."""
    app_repo = ApplicationRepository(db)
    review_repo = ReviewRepository(db)
    decision_repo = DecisionRepository(db)
    audit = AuditLogger(db)

    application = await app_repo.get_by_id(application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    # Find pending review
    reviews = await review_repo.get_by_application(application_id)
    pending = next((r for r in reviews if r.status == ReviewStatus.PENDING), None)
    if not pending:
        raise HTTPException(status_code=404, detail="No pending review found for this application")

    # Update review
    pending.status = ReviewStatus.COMPLETED
    pending.outcome = body.outcome
    pending.reviewer_actor = body.reviewer_actor
    pending.reviewer_note = body.reviewer_note
    pending.completed_at = datetime.now(timezone.utc)
    await review_repo.update(pending)

    # Override decision if reviewer changed outcome
    decision = await decision_repo.get_by_application(application_id)
    if decision:
        override_outcome_map = {
            ReviewOutcome.APPROVED: DecisionOutcome.APPROVE,
            ReviewOutcome.REJECTED: DecisionOutcome.REJECT,
            ReviewOutcome.ESCALATED: DecisionOutcome.REVIEW,
        }
        new_outcome = override_outcome_map[body.outcome]
        if new_outcome != decision.outcome:
            decision.overridden = True
            decision.override_outcome = new_outcome
            decision.override_reason = body.reviewer_note
            decision.override_actor = body.reviewer_actor
            decision.override_at = datetime.now(timezone.utc)
            await decision_repo.update(decision)

    # Update application status
    status_map = {
        ReviewOutcome.APPROVED: ApplicationStatus.APPROVED,
        ReviewOutcome.REJECTED: ApplicationStatus.REJECTED,
        ReviewOutcome.ESCALATED: ApplicationStatus.REVIEW,
    }
    application.status = status_map[body.outcome]
    await app_repo.update(application)

    await audit.log(
        event_type="review_completed",
        application_id=application_id,
        actor=body.reviewer_actor,
        step="human_review",
        payload={"outcome": body.outcome.value, "note": body.reviewer_note},
        notes=f"Human review completed: {body.outcome.value} by {body.reviewer_actor}",
    )

    return {
        "message": "Review submitted",
        "application_id": str(application_id),
        "review_outcome": body.outcome.value,
        "reviewer": body.reviewer_actor,
    }
