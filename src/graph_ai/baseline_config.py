"""
baseline_config.py - Institution baseline profiles for transaction velocity
and AML typology ratios.

Based on published FATF typology statistics and BIS payment data.
No real institution data is used here — these are reference ranges only.

Tune these to match your institution's known transaction patterns
(use your own aggregated/anonymised stats, never raw customer data).
"""

from dataclasses import dataclass, field


@dataclass
class TypologyRatios:
    """
    What % of total transactions should be flagged as each typology.
    FATF reference ranges included as comments.
    """
    smurfing: float = 0.025          # FATF: ~2-4% of flagged cases
    layering: float = 0.015          # FATF: ~1-3%
    circular: float = 0.010          # FATF: ~1-2%
    high_risk_country: float = 0.020 # FATF: ~2-5% depending on institution
    dormant_reactivation: float = 0.008  # internal estimate ~0.5-1.5%
    funnel_account: float = 0.008
    rapid_in_out: float = 0.010
    pep_linked: float = 0.004
    sanctions_watchlist: float = 0.004
    cash_to_crypto_bridge: float = 0.006
    round_amount_burst: float = 0.008
    mule_star_network: float = 0.008
    salary_mismatch: float = 0.006


@dataclass
class VelocityProfile:
    """
    Transaction velocity parameters — tune to your institution's baseline.
    All values are per-account-per-day unless noted.
    """
    # Average transactions per account per day
    avg_txn_per_account_per_day: float = 1.2

    # Typical transaction amount distribution (EUR)
    amount_mean: float = 4_500.0
    amount_std: float = 12_000.0
    amount_min: float = 10.0
    amount_max: float = 150_000.0

    # Smurfing threshold (just below typical reporting threshold)
    smurfing_amount: float = 9_900.0

    # Minimum number of transfers to form a smurfing burst
    smurfing_min_transfers: int = 12

    # Smurfing burst must stay within this rolling window
    smurfing_window_hours: int = 24

    # Peak hours (24h) — when most transactions occur
    peak_hours: list = field(default_factory=lambda: [9, 10, 11, 14, 15, 16])

    # Weekend transaction ratio vs weekday (0.0 = none, 1.0 = same as weekday)
    weekend_ratio: float = 0.15

    # Dormant account threshold (days of inactivity before "dormant")
    dormant_threshold_days: int = 180

    # Large transaction threshold (triggers enhanced due diligence flag)
    large_txn_threshold: float = 10_000.0


@dataclass
class InstitutionProfile:
    """
    Full institution baseline profile.
    Select a preset or customise all fields.
    """
    name: str = "Custom"
    typology_ratios: TypologyRatios = field(default_factory=TypologyRatios)
    velocity: VelocityProfile = field(default_factory=VelocityProfile)

    # % of customers that are high-risk
    high_risk_customer_pct: float = 0.08

    # % of companies that are offshore
    offshore_company_pct: float = 0.05

    # % of accounts that are dormant
    dormant_account_pct: float = 0.08

    # % of persons that are PEP
    pep_pct: float = 0.03

    # Primary operating currencies
    primary_currencies: list = field(default_factory=lambda: ["EUR", "USD", "GBP"])

    # Primary channels
    primary_channels: list = field(default_factory=lambda: ["SEPA", "SWIFT", "WIRE", "INTERNAL"])


# ── Preset profiles ───────────────────────────────────────────────────────────

PRESETS: dict[str, InstitutionProfile] = {

    "Retail Bank (EU)": InstitutionProfile(
        name="Retail Bank (EU)",
        typology_ratios=TypologyRatios(
            smurfing=0.020,
            layering=0.010,
            circular=0.008,
            high_risk_country=0.015,
            dormant_reactivation=0.005,
        ),
        velocity=VelocityProfile(
            avg_txn_per_account_per_day=2.1,
            amount_mean=1_200.0,
            amount_std=3_500.0,
            amount_min=5.0,
            amount_max=50_000.0,
            smurfing_amount=9_900.0,
            peak_hours=[8, 9, 10, 12, 13, 17],
            weekend_ratio=0.20,
            large_txn_threshold=10_000.0,
        ),
        high_risk_customer_pct=0.05,
        offshore_company_pct=0.03,
        dormant_account_pct=0.10,
        pep_pct=0.02,
        primary_currencies=["EUR", "GBP", "USD"],
        primary_channels=["SEPA", "INTERNAL", "WIRE"],
    ),

    "Private / Wealth Bank": InstitutionProfile(
        name="Private / Wealth Bank",
        typology_ratios=TypologyRatios(
            smurfing=0.010,
            layering=0.030,
            circular=0.015,
            high_risk_country=0.040,
            dormant_reactivation=0.012,
        ),
        velocity=VelocityProfile(
            avg_txn_per_account_per_day=0.4,
            amount_mean=85_000.0,
            amount_std=200_000.0,
            amount_min=1_000.0,
            amount_max=5_000_000.0,
            smurfing_amount=9_900.0,
            peak_hours=[10, 11, 14, 15],
            weekend_ratio=0.05,
            large_txn_threshold=50_000.0,
        ),
        high_risk_customer_pct=0.15,
        offshore_company_pct=0.20,
        dormant_account_pct=0.05,
        pep_pct=0.08,
        primary_currencies=["USD", "CHF", "EUR", "AED"],
        primary_channels=["SWIFT", "WIRE", "INTERNAL"],
    ),

    "Crypto / Fintech": InstitutionProfile(
        name="Crypto / Fintech",
        typology_ratios=TypologyRatios(
            smurfing=0.035,
            layering=0.025,
            circular=0.030,
            high_risk_country=0.050,
            dormant_reactivation=0.015,
        ),
        velocity=VelocityProfile(
            avg_txn_per_account_per_day=5.5,
            amount_mean=800.0,
            amount_std=4_000.0,
            amount_min=1.0,
            amount_max=500_000.0,
            smurfing_amount=9_900.0,
            peak_hours=list(range(0, 24)),  # 24/7
            weekend_ratio=0.90,
            large_txn_threshold=10_000.0,
        ),
        high_risk_customer_pct=0.12,
        offshore_company_pct=0.10,
        dormant_account_pct=0.15,
        pep_pct=0.02,
        primary_currencies=["USDT", "USD", "EUR"],
        primary_channels=["CRYPTO", "ACH", "WIRE"],
    ),

    "Correspondent Bank": InstitutionProfile(
        name="Correspondent Bank",
        typology_ratios=TypologyRatios(
            smurfing=0.015,
            layering=0.040,
            circular=0.020,
            high_risk_country=0.060,
            dormant_reactivation=0.010,
        ),
        velocity=VelocityProfile(
            avg_txn_per_account_per_day=0.8,
            amount_mean=250_000.0,
            amount_std=800_000.0,
            amount_min=10_000.0,
            amount_max=50_000_000.0,
            smurfing_amount=9_900.0,
            peak_hours=[9, 10, 11, 14, 15],
            weekend_ratio=0.05,
            large_txn_threshold=100_000.0,
        ),
        high_risk_customer_pct=0.20,
        offshore_company_pct=0.25,
        dormant_account_pct=0.06,
        pep_pct=0.10,
        primary_currencies=["USD", "EUR", "GBP"],
        primary_channels=["SWIFT", "WIRE"],
    ),
}
