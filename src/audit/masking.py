"""
PII masking utilities for audit logs.
Sensitive fields are masked before being written to the audit trail.
"""
import re
from typing import Any


MASKED_FIELDS = {
    "date_of_birth",
    "dob",
    "passport_number",
    "document_number",
    "national_id_number",
    "identification_number",
    "tax_id",
    "tax_number",
    "tax_identification_number",
    "tin",
    "api_key",
    "password",
    "secret",
    "token",
    "ssn",
    "social_security",
}

PARTIAL_MASK_FIELDS = {
    "full_name",
    "first_name",
    "last_name",
    "name",
    "email",
    "phone",
    "address",
    "postcode",
}


def mask_value(key: str, value: Any) -> Any:
    """Mask or partially mask a value based on its field name."""
    key_lower = key.lower()

    if key_lower in MASKED_FIELDS:
        return "***REDACTED***"

    if key_lower in PARTIAL_MASK_FIELDS:
        if isinstance(value, str) and len(value) > 2:
            return value[:2] + "*" * (len(value) - 2)

    return value


def mask_dict(data: dict, depth: int = 0) -> dict:
    """Recursively mask sensitive fields in a dictionary."""
    if depth > 5:
        return data

    masked = {}
    for key, value in data.items():
        if isinstance(value, dict):
            masked[key] = mask_dict(value, depth + 1)
        elif isinstance(value, list):
            masked[key] = [
                mask_dict(item, depth + 1) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            masked[key] = mask_value(key, value)
    return masked


def mask_prompt(prompt: str) -> str:
    """Mask potential PII patterns in LLM prompts before logging."""
    # Mask date patterns
    prompt = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "****-**-**", prompt)
    # Mask passport-like numbers
    prompt = re.sub(r"\b[A-Z]{1,2}\d{6,9}\b", "***DOCNUM***", prompt)
    # Mask email addresses
    prompt = re.sub(r"\b[\w.+-]+@[\w-]+\.[a-zA-Z]{2,}\b", "***EMAIL***", prompt)
    return prompt
