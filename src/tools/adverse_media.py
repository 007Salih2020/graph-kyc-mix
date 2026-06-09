"""
Adverse media screening tool.
Uses local mock data in demo/offline mode.
"""
import json
from pathlib import Path
from typing import Optional

ADVERSE_MEDIA_FILE = Path(__file__).parent.parent.parent / "mock_data" / "adverse_media.json"

_cache: Optional[list] = None


def _load_data() -> list:
    global _cache
    if _cache is None:
        with open(ADVERSE_MEDIA_FILE) as f:
            _cache = json.load(f)
    return _cache


def check_adverse_media(full_name: str) -> dict:
    """
    Check for adverse media mentions.

    Returns:
        dict with keys: risk_level (str: none/low/medium/high), articles (list), notes (str)
    """
    entries = _load_data()
    name_lower = full_name.lower().strip()
    matches = []

    for entry in entries:
        if name_lower in entry.get("subject", "").lower():
            matches.append(entry)

    if not matches:
        return {"risk_level": "none", "articles": [], "notes": "No adverse media found"}

    # Determine risk level from highest severity match
    severities = [m.get("severity", "low") for m in matches]
    if "high" in severities:
        risk_level = "high"
    elif "medium" in severities:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "risk_level": risk_level,
        "articles": matches,
        "notes": f"Found {len(matches)} adverse media article(s), highest severity: {risk_level}",
    }
