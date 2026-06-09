"""
Document upload and analysis endpoints.
"""
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.application import Document, DocumentStatus, DocumentType
from src.storage.db import get_db
from src.storage.repositories import ApplicationRepository, DocumentRepository
from src.tools.document_intelligence import analyse_document

router = APIRouter(prefix="/applications", tags=["Documents"])


@router.post("/{application_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    application_id: UUID,
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload a document for an application and run extraction."""
    app_repo = ApplicationRepository(db)
    doc_repo = DocumentRepository(db)

    application = await app_repo.get_by_id(application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    file_content = await file.read()

    # Run document intelligence extraction
    extraction = analyse_document(
        document_type=document_type.value,
        file_content=file_content,
        filename=file.filename or "",
    )

    document = Document(
        id=str(uuid.uuid4()),
        application_id=str(application_id),
        document_type=document_type,
        filename=file.filename or f"{document_type.value}.pdf",
        status=DocumentStatus.ANALYSED,
        extracted_fields=extraction["fields"],
        extraction_confidence=extraction["confidence"],
        validation_notes=extraction["notes"],
    )
    document = await doc_repo.create(document)

    return {
        "document_id": str(document.id),
        "document_type": document.document_type.value,
        "filename": document.filename,
        "extraction_confidence": document.extraction_confidence,
        "extracted_fields": document.extracted_fields,
        "notes": document.validation_notes,
    }
