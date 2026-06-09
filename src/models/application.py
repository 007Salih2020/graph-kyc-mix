"""
SQLAlchemy ORM models for KYC applications and documents.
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


class ApplicationType(str, PyEnum):
    RETAIL = "retail"
    SME = "sme"
    CORPORATE = "corporate"


class ApplicationStatus(str, PyEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"
    INCOMPLETE = "incomplete"


class Application(Base):
    __tablename__ = "applications"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    reference = Column(String(32), unique=True, nullable=False, index=True)
    application_type = Column(Enum(ApplicationType), nullable=False)
    status = Column(Enum(ApplicationStatus), nullable=False, default=ApplicationStatus.PENDING)
    applicant_data = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    submitted_by = Column(String(128), nullable=True)

    documents = relationship("Document", back_populates="application", cascade="all, delete-orphan")
    decision = relationship("Decision", back_populates="application", uselist=False, cascade="all, delete-orphan")
    reviews = relationship("Review", back_populates="application", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="application", cascade="all, delete-orphan")


class DocumentType(str, PyEnum):
    PASSPORT = "passport"
    NATIONAL_ID = "national_id"
    UTILITY_BILL = "utility_bill"
    CERTIFICATE_OF_INCORPORATION = "certificate_of_incorporation"
    COMPANY_REGISTRY_EXTRACT = "company_registry_extract"
    OTHER = "other"


class DocumentStatus(str, PyEnum):
    UPLOADED = "uploaded"
    ANALYSED = "analysed"
    FAILED = "failed"


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id = Column(String(36), ForeignKey("applications.id"), nullable=False)
    document_type = Column(Enum(DocumentType), nullable=False)
    filename = Column(String(256), nullable=False)
    status = Column(Enum(DocumentStatus), nullable=False, default=DocumentStatus.UPLOADED)
    extracted_fields = Column(JSON, nullable=True)
    extraction_confidence = Column(Float, nullable=True)
    validation_notes = Column(Text, nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    application = relationship("Application", back_populates="documents")
