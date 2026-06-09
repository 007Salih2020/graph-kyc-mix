"""
Application completeness checker.
"""
from typing import List

from src.policies.thresholds import REQUIRED_DOCUMENTS


def check_completeness(application_type: str, present_doc_types: List[str]) -> dict:
    """
    Check whether all required documents are present.

    Returns:
        dict with keys: complete (bool), missing (list), present (list)
    """
    required = REQUIRED_DOCUMENTS.get(application_type, [])
    missing = [doc for doc in required if doc not in present_doc_types]
    return {
        "complete": len(missing) == 0,
        "missing": missing,
        "present": present_doc_types,
        "required": required,
    }
