"""
ai_enrichment.py - Optional Azure OpenAI enrichment module.
Only activates if AZURE_OPENAI_API_KEY is set in .env.
Generates analyst notes, suspicious descriptions, and transaction labels.
"""

import logging
from typing import Optional

from src.graph_ai import config
from src.graph_ai.models import Transaction

logger = logging.getLogger(__name__)

_client = None


def _get_client():
    """Lazy-load Azure OpenAI client only if credentials are present."""
    global _client
    if _client is not None:
        return _client
    if not config.AZURE_OPENAI_API_KEY:
        return None
    try:
        from openai import AzureOpenAI
        _client = AzureOpenAI(
            azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
            api_key=config.AZURE_OPENAI_API_KEY,
            api_version=config.AZURE_OPENAI_API_VERSION,
        )
        logger.info("Azure OpenAI client initialized.")
        return _client
    except Exception as e:
        logger.warning(f"Azure OpenAI init failed: {e}")
        return None


def enrich_transaction(txn: Transaction) -> Optional[str]:
    """
    Use Azure OpenAI to generate an analyst note for a suspicious transaction.
    Returns None if OpenAI is not configured.
    """
    client = _get_client()
    if not client:
        return None

    prompt = (
        f"You are an AML analyst. Write a concise 2-sentence analyst note for this transaction:\n"
        f"Amount: {txn.amount} {txn.currency}\n"
        f"Channel: {txn.channel}\n"
        f"Typology: {txn.typology}\n"
        f"Suspicious: {txn.suspicious_flag}\n"
        f"Note should be professional, risk-focused, and suitable for a SAR filing."
    )

    try:
        response = client.chat.completions.create(
            model=config.AZURE_OPENAI_DEPLOYMENT,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=120,
            temperature=0.4,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        logger.warning(f"OpenAI enrichment failed for {txn.id}: {e}")
        return None


def enrich_suspicious_transactions(transactions: list[Transaction]) -> list[Transaction]:
    """
    Enrich all suspicious transactions with AI-generated analyst notes.
    Skips gracefully if Azure OpenAI is not configured.
    """
    client = _get_client()
    if not client:
        logger.info("Azure OpenAI not configured - skipping AI enrichment.")
        return transactions

    enriched = 0
    for txn in transactions:
        if txn.suspicious_flag and not txn.analyst_note:
            note = enrich_transaction(txn)
            if note:
                txn.analyst_note = note
                enriched += 1

    logger.info(f"AI enrichment complete: {enriched} transactions enriched.")
    return transactions
