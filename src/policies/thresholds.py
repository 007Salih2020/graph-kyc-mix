"""
Configurable policy thresholds for KYC decision engine.
All thresholds are loaded from settings so they can be tuned per environment.
"""
from src.config import get_settings


def get_confidence_threshold() -> float:
    """Cases below this confidence score are routed to human review."""
    return get_settings().confidence_threshold


def get_risk_high_threshold() -> int:
    """Risk scores at or above this value are HIGH risk."""
    return get_settings().risk_score_high_threshold


def get_risk_very_high_threshold() -> int:
    """Risk scores at or above this value are VERY_HIGH risk."""
    return get_settings().risk_score_very_high_threshold


def get_risk_medium_threshold() -> int:
    """Risk scores at or above this value are MEDIUM risk."""
    return get_settings().risk_score_medium_threshold


# Document completeness requirements per application type
REQUIRED_DOCUMENTS = {
    "retail": ["passport", "utility_bill"],
    "sme": ["certificate_of_incorporation", "passport"],
    "corporate": ["certificate_of_incorporation", "company_registry_extract"],
}

# Risk score weights for each check
RISK_WEIGHTS = {
    "sanctions_hit": 60,
    "pep_hit": 25,
    "adverse_media_high": 20,
    "adverse_media_medium": 10,
    "address_validation_failed": 10,
    "document_mismatch": 15,
    "missing_critical_document": 20,
    "complex_corporate_structure": 15,
    "high_risk_jurisdiction": 20,
    "fatf_call_for_action": 30,
    "fatf_increased_monitoring": 15,
    "fatca_missing_form": 15,
    "crs_missing_self_certification": 10,
    "data_inconsistency": 10,
}

# Confidence penalties
CONFIDENCE_PENALTIES = {
    "document_extraction_low": 0.15,
    "data_mismatch": 0.10,
    "missing_document": 0.10,
    "adverse_media_uncertain": 0.05,
}

# EBA-style risk factor buckets used for internal scoring transparency.
# This is an implementation choice to structure the score by category;
# EBA/GL/2021/02 does not prescribe a single mandatory numeric scale.
RISK_FACTOR_CATEGORIES = (
    "customer",
    "geographic",
    "product_service",
    "delivery_channel",
)
