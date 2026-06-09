"""
Company profile helpers for SME / corporate onboarding.

This module captures business information in a way that is closer to
international banking practice for legal entities:
- employee headcount
- annual turnover / revenue
- derived enterprise size classification

The derived SME size classes follow the EU SME definition used widely in
European banking and regulatory contexts. This demo does not collect
balance-sheet total, so the classification is an operational approximation.
"""
from __future__ import annotations

from typing import Optional


EU_SME_STANDARD = "EU Commission Recommendation 2003/361/EC"


def classify_enterprise_size(
    employee_count: Optional[int],
    annual_turnover_eur: Optional[float],
) -> dict:
    """
    Classify a company using employee count and annual turnover in EUR.

    This uses the commonly referenced EU SME thresholds:
    - micro: <10 employees and <= EUR 2m turnover
    - small: <50 employees and <= EUR 10m turnover
    - medium: <250 employees and <= EUR 50m turnover
    - otherwise large

    Returns a dict suitable for storing in applicant_data.
    """
    employees = max(int(employee_count or 0), 0) if employee_count is not None else None
    turnover = float(annual_turnover_eur) if annual_turnover_eur is not None else None

    if employees is None or turnover is None:
        return {
            "classification": "undetermined",
            "standard": EU_SME_STANDARD,
            "notes": (
                "Enterprise size could not be derived because employee count or annual turnover "
                "is missing. This demo uses employee count and annual turnover only."
            ),
        }

    if employees < 10 and turnover <= 2_000_000:
        classification = "micro"
    elif employees < 50 and turnover <= 10_000_000:
        classification = "small"
    elif employees < 250 and turnover <= 50_000_000:
        classification = "medium"
    else:
        classification = "large"

    return {
        "classification": classification,
        "standard": EU_SME_STANDARD,
        "notes": (
            f"Derived from {employees} employees and annual turnover EUR {turnover:,.2f}. "
            "Balance-sheet total is not collected in this demo."
        ),
    }
