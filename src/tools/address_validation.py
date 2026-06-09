"""
Address validation tool.
Uses local mock data in demo/offline mode.
"""
import json
from pathlib import Path
from typing import Optional

ADDRESS_FILE = Path(__file__).parent.parent.parent / "mock_data" / "address_validation.json"

_cache: Optional[dict] = None


def _load_data() -> dict:
    global _cache
    if _cache is None:
        with open(ADDRESS_FILE) as f:
            _cache = json.load(f)
    return _cache


def validate_address(postcode: str, address_line: str = "") -> dict:
    """
    Validate a residential or business address.

    Returns:
        dict with keys: valid (bool), normalised_address (str|None), notes (str)
    """
    data = _load_data()
    key = postcode.strip().upper().replace(" ", "")

    if key in data:
        entry = data[key]
        return {
            "valid": True,
            "normalised_address": entry.get("normalised", address_line),
            "notes": "Address validated against reference data",
        }

    # Postcodes not in mock data are treated as unverifiable in demo mode
    return {
        "valid": False,
        "normalised_address": None,
        "notes": f"Postcode {postcode} could not be validated (not in demo dataset)",
    }
