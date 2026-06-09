"""
SQLAlchemy ORM model for audit logs.
SQLite-compatible: uses String for UUID, JSON for JSONB.
"""
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.orm import relationship

from src.storage.db import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id = Column(String(36), ForeignKey("applications.id"), nullable=True)

    event_type = Column(String(64), nullable=False, index=True)
    actor = Column(String(128), nullable=True)
    step = Column(String(128), nullable=True)
    payload = Column(JSON, nullable=True)
    notes = Column(Text, nullable=True)
    risk_score_snapshot = Column(String(16), nullable=True)
    confidence_snapshot = Column(String(16), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    application = relationship("Application", back_populates="audit_logs")
