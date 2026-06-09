"""
Audit logger — writes structured, masked audit events to the database.
Every workflow step, tool call, rule trigger, and decision transition is logged here.
"""
from typing import Any, Optional
from uuid import UUID

import structlog

from src.audit.masking import mask_dict
from src.models.audit import AuditLog

logger = structlog.get_logger(__name__)


class AuditLogger:
    """
    Writes audit events to the database via the provided session.
    All payloads are masked before persistence.
    """

    def __init__(self, session):
        self.session = session

    async def log(
        self,
        event_type: str,
        application_id: Optional[UUID] = None,
        actor: str = "system",
        step: Optional[str] = None,
        payload: Optional[dict] = None,
        notes: Optional[str] = None,
        risk_score: Optional[int] = None,
        confidence: Optional[float] = None,
    ) -> AuditLog:
        masked_payload = mask_dict(payload or {})

        entry = AuditLog(
            application_id=str(application_id) if application_id else None,
            event_type=event_type,
            actor=actor,
            step=step,
            payload=masked_payload,
            notes=notes,
            risk_score_snapshot=str(risk_score) if risk_score is not None else None,
            confidence_snapshot=f"{confidence:.2f}" if confidence is not None else None,
        )
        self.session.add(entry)
        await self.session.flush()

        logger.info(
            "audit_event",
            event_type=event_type,
            application_id=str(application_id) if application_id else None,
            actor=actor,
            step=step,
            notes=notes,
        )
        return entry
