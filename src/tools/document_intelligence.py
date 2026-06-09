"""
Document intelligence tool.
Uses Azure AI Document Intelligence when available, falls back to mock extraction in demo mode.
"""
from typing import Optional

from src.config import get_settings


def analyse_document(
    document_type: str,
    file_content: Optional[bytes] = None,
    filename: str = "",
) -> dict:
    """
    Extract structured fields from a document.

    Returns:
        dict with keys: fields (dict), confidence (float), notes (str)
    """
    settings = get_settings()

    if not settings.offline_demo_mode and settings.azure_document_intelligence_endpoint:
        return _analyse_with_azure(document_type, file_content, filename)
    else:
        return _mock_extraction(document_type, filename)


def _analyse_with_azure(document_type: str, file_content: bytes, filename: str) -> dict:
    """Call Azure AI Document Intelligence."""
    try:
        from azure.ai.formrecognizer import DocumentAnalysisClient
        from azure.core.credentials import AzureKeyCredential

        settings = get_settings()
        client = DocumentAnalysisClient(
            endpoint=settings.azure_document_intelligence_endpoint,
            credential=AzureKeyCredential(settings.azure_document_intelligence_key),
        )

        model_map = {
            "passport": "prebuilt-idDocument",
            "national_id": "prebuilt-idDocument",
            "utility_bill": "prebuilt-document",
            "certificate_of_incorporation": "prebuilt-document",
            "company_registry_extract": "prebuilt-document",
        }
        model_id = model_map.get(document_type, "prebuilt-document")

        import io
        poller = client.begin_analyze_document(model_id, document=io.BytesIO(file_content))
        result = poller.result()

        fields = {}
        confidence_scores = []

        for doc in result.documents:
            for field_name, field in doc.fields.items():
                if field.value is not None:
                    fields[field_name] = str(field.value)
                    if field.confidence:
                        confidence_scores.append(field.confidence)

        avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.5

        return {
            "fields": fields,
            "confidence": round(avg_confidence, 2),
            "notes": f"Extracted {len(fields)} fields via Azure Document Intelligence",
        }

    except Exception as e:
        return {
            "fields": {},
            "confidence": 0.0,
            "notes": f"Azure Document Intelligence error: {str(e)}",
        }


def _mock_extraction(document_type: str, filename: str) -> dict:
    """Return mock extracted fields for demo/offline mode."""
    mock_data = {
        "passport": {
            "fields": {
                "given_names": "JOHN",
                "surname": "DOE",
                "date_of_birth": "1985-03-15",
                "nationality": "GBR",
                "document_number": "123456789",
                "expiry_date": "2030-03-14",
            },
            "confidence": 0.95,
            "notes": "Mock extraction — passport fields (demo mode)",
        },
        "national_id": {
            "fields": {
                "given_names": "JOHN",
                "surname": "DOE",
                "date_of_birth": "1985-03-15",
                "nationality": "GBR",
                "document_number": "ID987654321",
            },
            "confidence": 0.92,
            "notes": "Mock extraction — national ID fields (demo mode)",
        },
        "utility_bill": {
            "fields": {
                "name": "John Doe",
                "address": "123 High Street, London, SW1A 1AA",
                "issue_date": "2024-01-15",
                "provider": "British Gas",
            },
            "confidence": 0.88,
            "notes": "Mock extraction — utility bill fields (demo mode)",
        },
        "certificate_of_incorporation": {
            "fields": {
                "company_name": "ACME SOLUTIONS LTD",
                "registration_number": "12345678",
                "incorporation_date": "2015-06-01",
                "country": "England and Wales",
            },
            "confidence": 0.93,
            "notes": "Mock extraction — certificate of incorporation (demo mode)",
        },
        "company_registry_extract": {
            "fields": {
                "company_name": "ACME SOLUTIONS LTD",
                "registration_number": "12345678",
                "status": "Active",
                "registered_address": "1 Business Park, London, EC1A 1BB",
            },
            "confidence": 0.91,
            "notes": "Mock extraction — company registry extract (demo mode)",
        },
    }

    return mock_data.get(
        document_type,
        {
            "fields": {},
            "confidence": 0.5,
            "notes": f"No mock template for document type: {document_type}",
        },
    )


def validate_document_against_application(
    extracted_fields: dict, applicant_data: dict, document_type: str
) -> list:
    """
    Compare extracted document fields against application data.
    Returns a list of mismatched field names.
    """
    mismatches = []

    if document_type in ("passport", "national_id"):
        # Check name
        doc_surname = extracted_fields.get("surname", "").upper()
        app_surname = applicant_data.get("last_name", "").upper()
        if doc_surname and app_surname and doc_surname != app_surname:
            mismatches.append("surname")

        # Check DOB
        doc_dob = extracted_fields.get("date_of_birth", "")
        app_dob = applicant_data.get("date_of_birth", "")
        if doc_dob and app_dob and doc_dob != app_dob:
            mismatches.append("date_of_birth")

    if document_type == "utility_bill":
        doc_name = extracted_fields.get("name", "").upper()
        app_name = f"{applicant_data.get('first_name', '')} {applicant_data.get('last_name', '')}".upper()
        if doc_name and app_name.strip() and doc_name not in app_name and app_name not in doc_name:
            mismatches.append("name_on_bill")

    return mismatches
