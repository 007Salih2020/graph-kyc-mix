"""
Audit trail endpoints.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.storage.db import get_db
from src.storage.repositories import AuditRepository

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("/{application_id}")
async def get_audit_trail(
    application_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get the full audit trail for an application."""
    repo = AuditRepository(db)
    logs = await repo.get_by_application(application_id)

    if not logs:
        raise HTTPException(status_code=404, detail="No audit records found for this application")

    return {
        "application_id": str(application_id),
        "total_events": len(logs),
        "events": [
            {
                "id": str(log.id),
                "event_type": log.event_type,
                "actor": log.actor,
                "step": log.step,
                "notes": log.notes,
                "risk_score_snapshot": log.risk_score_snapshot,
                "confidence_snapshot": log.confidence_snapshot,
                "payload": log.payload,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
    }
