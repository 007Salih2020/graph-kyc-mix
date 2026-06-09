"""
SQLAlchemy ORM model for KYC decisions.
SQLite-compatible: uses String for UUID, JSON for JSONB.
"""
import uuid
from enum import Enum as PyEnum

from sqlalchemy import (
    Boolean, Column, DateTime, Enum, Float,
    ForeignKey, Integer, JSON, String, Text, func,
)
from sqlalchemy.orm import relationship

from src.storage.db import Base


class DecisionOutcome(str, PyEnum):
    APPROVE = "APPROVE"
    REVIEW = "REVIEW"
    REJECT = "REJECT"


class Decision(Base):
    __tablename__ = "decisions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id = Column(String(36), ForeignKey("applications.id"), nullable=False, unique=True)

    outcome = Column(Enum(DecisionOutcome), nullable=False)
    confidence_score = Column(Float, nullable=False)
    risk_score = Column(Integer, nullable=False)

    reasons = Column(JSON, nullable=False, default=list)
    triggered_rules = Column(JSON, nullable=False, default=list)
    evidence_references = Column(JSON, nullable=False, default=list)
    missing_documents = Column(JSON, nullable=False, default=list)

    human_review_required = Column(Boolean, nullable=False, default=False)
    sanctions_hit = Column(Boolean, nullable=False, default=False)
    pep_hit = Column(Boolean, nullable=False, default=False)
    adverse_media_hit = Column(Boolean, nullable=False, default=False)

    ai_summary = Column(Text, nullable=True)

    overridden = Column(Boolean, nullable=False, default=False)
    override_outcome = Column(Enum(DecisionOutcome), nullable=True)
    override_reason = Column(Text, nullable=True)
    override_actor = Column(String(128), nullable=True)
    override_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    application = relationship("Application", back_populates="decision")
