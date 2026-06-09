"""Utility functions for generating identifiers."""
import random
import string
from datetime import datetime


def generate_reference() -> str:
    """Generate a human-readable case reference like KYC-20240315-A3F7."""
    date_part = datetime.utcnow().strftime("%Y%m%d")
    rand_part = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"KYC-{date_part}-{rand_part}"
