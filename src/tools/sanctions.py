"""
Sanctions screening tool.
Uses local mock data in demo/offline mode.
In production, replace with a validated sanctions data provider.
"""
import json
from pathlib import Path
from typing import Optional

SANCTIONS_FILE = Path(__file__).parent.parent.parent / "mock_data" / "sanctions.json"

_sanctions_cache: Optional[list] = None


def _load_sanctions() -> list:
    global _sanctions_cache
    if _sanctions_cache is None:
        with open(SANCTIONS_FILE) as f:
            _sanctions_cache = json.load(f)
    return _sanctions_cache


def check_sanctions(full_name: str, date_of_birth: Optional[str] = None) -> dict:
    """
    Check an individual or entity against the sanctions list.

    Returns:
        dict with keys: hit (bool), match_score (float), matched_entry (dict|None), notes (str)
    """
    entries = _load_sanctions()
    name_lower = full_name.lower().strip()

    for entry in entries:
        entry_name = entry.get("name", "").lower().strip()
        # Exact match
        if entry_name == name_lower:
            return {
                "hit": True,
                "match_score": 1.0,
                "matched_entry": entry,
                "notes": f"Exact match on sanctions list: {entry.get('list_name', 'UNKNOWN')}",
            }
        # Partial match (fuzzy — in production use a proper fuzzy matching library)
        name_parts = name_lower.split()
        entry_parts = entry_name.split()
        common = set(name_parts) & set(entry_parts)
        if len(entry_parts) >= 2 and set(entry_parts).issubset(set(name_parts)):
            score = len(entry_parts) / len(name_parts)
            return {
                "hit": True,
                "match_score": round(score, 2),
                "matched_entry": entry,
                "notes": f"Listed-name subset match on sanctions list (score={score:.2f})",
            }
        if len(common) >= 2 and len(name_parts) >= 2:
            score = len(common) / max(len(name_parts), len(entry_parts))
            if score >= 0.8:
                return {
                    "hit": True,
                    "match_score": round(score, 2),
                    "matched_entry": entry,
                    "notes": f"Partial name match on sanctions list (score={score:.2f})",
                }

    return {
        "hit": False,
        "match_score": 0.0,
        "matched_entry": None,
        "notes": "No sanctions match found",
    }
