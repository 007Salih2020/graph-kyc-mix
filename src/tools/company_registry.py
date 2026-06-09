"""
Company registry lookup tool.
Uses local mock data in demo/offline mode.
"""
import json
from pathlib import Path
from typing import Optional

REGISTRY_FILE = Path(__file__).parent.parent.parent / "mock_data" / "company_registry.json"

_cache: Optional[dict] = None


def _load_data() -> dict:
    global _cache
    if _cache is None:
        with open(REGISTRY_FILE) as f:
            _cache = json.load(f)
    return _cache


def lookup_company(registration_number: str, country: str = "") -> dict:
    """
    Look up a company in the registry.

    Returns:
        dict with keys: found (bool), company_data (dict|None), status (str), notes (str)
    """
    data = _load_data()
    key = registration_number.strip().upper()

    if key in data:
        company = data[key]
        return {
            "found": True,
            "company_data": company,
            "status": company.get("status", "unknown"),
            "notes": f"Company found: {company.get('name', '')} — Status: {company.get('status', '')}",
        }

    return {
        "found": False,
        "company_data": None,
        "status": "not_found",
        "notes": f"Company registration {registration_number} not found in registry",
    }


def assess_ownership_complexity(beneficial_owners: list) -> int:
    """
    Assess corporate ownership complexity.
    Returns a score from 0 (simple) to 5 (very complex).
    """
    if not beneficial_owners:
        return 0

    score = 0
    if len(beneficial_owners) > 5:
        score += 2
    elif len(beneficial_owners) > 2:
        score += 1

    # Check for nested/layered ownership
    for owner in beneficial_owners:
        if owner.get("is_corporate", False):
            score += 1
        if owner.get("jurisdiction", "") not in ("GB", "US", "DE", "FR", "NL", ""):
            score += 1

    return min(score, 5)
