"""
PEP (Politically Exposed Person) screening tool.
Uses local mock data by default and can optionally consume a configured remote JSON feed.
"""
import json
from pathlib import Path
from typing import Optional

import httpx

from src.config import get_settings
from src.tools.regulatory_checks import (
    PEP_PUBLIC_FUNCTION_ROLES,
    get_current_nationalities,
    get_former_nationalities,
    normalise_country_code,
)

PEP_FILE = Path(__file__).parent.parent.parent / "mock_data" / "pep.json"

_pep_cache: Optional[list] = None
_remote_cache: Optional[list] = None


def _load_pep() -> list:
    global _pep_cache
    if _pep_cache is None:
        with open(PEP_FILE) as f:
            _pep_cache = json.load(f)
    return _pep_cache


def _load_remote_pep() -> list:
    """Load an optional remote PEP feed when explicitly configured."""
    global _remote_cache
    settings = get_settings()
    if not settings.pep_data_url:
        return []

    if _remote_cache is not None:
        return _remote_cache

    try:
        response = httpx.get(settings.pep_data_url, timeout=1.5, follow_redirects=True)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, list):
            _remote_cache = payload
        elif isinstance(payload, dict):
            _remote_cache = payload.get("entries", [])
        else:
            _remote_cache = []
    except Exception:
        _remote_cache = []
    return _remote_cache


def _self_declared_pep(applicant_data: Optional[dict]) -> Optional[dict]:
    if not applicant_data:
        return None

    declared = bool(applicant_data.get("pep_self_declared"))
    selected_roles = applicant_data.get("pep_roles") or []
    normalised_roles = [str(role).strip() for role in selected_roles if str(role).strip()]
    pep_status = str(applicant_data.get("pep_status") or "current").strip().lower()
    pep_country = normalise_country_code(applicant_data.get("pep_country"))

    if not declared and not normalised_roles:
        return None

    display_roles = normalised_roles or PEP_PUBLIC_FUNCTION_ROLES[:1]
    category = "SELF_DECLARED_CURRENT_PEP" if pep_status != "former" else "SELF_DECLARED_FORMER_PEP"
    role_text = ", ".join(display_roles)
    country_text = pep_country or "unspecified country"
    return {
        "hit": True,
        "pep_category": category,
        "matched_entry": {
            "name": applicant_data.get("full_name", ""),
            "role": role_text,
            "country": pep_country,
            "category": category,
            "active": pep_status != "former",
            "source": "self_declaration",
        },
        "notes": f"Self-declared PEP/public function ({pep_status}): {role_text}, {country_text}",
    }


def _iter_entries() -> list:
    return _load_pep() + _load_remote_pep()


def check_pep(
    full_name: str,
    nationality: Optional[str] = None,
    applicant_data: Optional[dict] = None,
) -> dict:
    """
    Check an individual against the PEP list.

    Returns:
        dict with keys: hit (bool), pep_category (str|None), matched_entry (dict|None), notes (str)
    """
    self_declared = _self_declared_pep(applicant_data)
    if self_declared:
        return self_declared

    entries = _iter_entries()
    name_lower = full_name.lower().strip()
    candidate_nationalities = set()
    if applicant_data:
        candidate_nationalities.update(get_current_nationalities(applicant_data))
        candidate_nationalities.update(get_former_nationalities(applicant_data))
        pep_country = normalise_country_code(applicant_data.get("pep_country"))
        if pep_country:
            candidate_nationalities.add(pep_country)
    elif nationality:
        candidate_nationalities.add(normalise_country_code(nationality))

    for entry in entries:
        entry_name = entry.get("name", "").lower().strip()
        entry_country = normalise_country_code(entry.get("country"))
        if candidate_nationalities and entry_country and entry_country not in candidate_nationalities:
            continue

        if entry_name == name_lower:
            return {
                "hit": True,
                "pep_category": entry.get("category", "UNKNOWN"),
                "matched_entry": entry,
                "notes": f"PEP match: {entry.get('role', 'Unknown role')}, {entry.get('country', '')}",
            }
        # Partial match
        name_parts = set(name_lower.split())
        entry_parts = set(entry_name.split())
        if len(name_parts & entry_parts) >= 2:
            score = len(name_parts & entry_parts) / max(len(name_parts), len(entry_parts))
            if score >= 0.85:
                return {
                    "hit": True,
                    "pep_category": entry.get("category", "UNKNOWN"),
                    "matched_entry": entry,
                    "notes": f"Partial PEP match (score={score:.2f}): {entry.get('role', '')}",
                }

    return {
        "hit": False,
        "pep_category": None,
        "matched_entry": None,
        "notes": "No PEP match found",
    }
