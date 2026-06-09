"""
SQLAlchemy ORM model for human review queue entries.
SQLite-compatible: uses String for UUID.
"""
import uuid
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import relationship

from src.storage.db import Base


class ReviewStatus(str, PyEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class ReviewOutcome(str, PyEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    ESCALATED = "escalated"


class Review(Base):
    __tablename__ = "reviews"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id = Column(String(36), ForeignKey("applications.id"), nullable=False)

    status = Column(Enum(ReviewStatus), nullable=False, default=ReviewStatus.PENDING)
    outcome = Column(Enum(ReviewOutcome), nullable=True)
    assigned_to = Column(String(128), nullable=True)
    reviewer_actor = Column(String(128), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    routing_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)

    application = relationship("Application", back_populates="reviews")
