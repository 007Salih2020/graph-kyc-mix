"""
config.py - Central configuration loader for Sentinel Graph AI.
Reads from .env file. All values have safe defaults.
GDPR: No real data is ever loaded or stored. Faker-only synthetic generation.
"""

import os
import logging
from dotenv import load_dotenv

load_dotenv()

# --- Logging setup ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)

# --- Seed ---
RANDOM_SEED: int = int(os.getenv("RANDOM_SEED", "42"))

# --- Scale ---
NUM_PERSONS: int = int(os.getenv("NUM_PERSONS", "100"))
NUM_COMPANIES: int = int(os.getenv("NUM_COMPANIES", "30"))
NUM_ACCOUNTS: int = int(os.getenv("NUM_ACCOUNTS", "150"))
NUM_TRANSACTIONS: int = int(os.getenv("NUM_TRANSACTIONS", "500"))

# --- Output ---
OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", "data/output")

# --- Azure OpenAI (optional) ---
AZURE_OPENAI_ENDPOINT: str = os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_API_KEY: str = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_DEPLOYMENT: str = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4")
AZURE_OPENAI_API_VERSION: str = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01")

# --- High-risk countries for AML typologies ---
HIGH_RISK_COUNTRIES: list[str] = [
    "IR", "KP", "MM", "SY", "YE", "LY", "SO", "SD", "VE", "CU"
]

# --- Synthetic watchlist countries for screening test cases ---
SANCTIONS_WATCHLIST_COUNTRIES: list[str] = [
    "IR", "KP", "SY", "CU"
]

# --- Currencies ---
CURRENCIES: list[str] = ["EUR", "USD", "GBP", "CHF", "AED", "USDT"]

# --- Transaction channels ---
CHANNELS: list[str] = ["SWIFT", "SEPA", "WIRE", "CRYPTO", "INTERNAL", "ACH"]
