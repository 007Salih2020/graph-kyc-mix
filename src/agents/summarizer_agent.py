"""
Summarizer agent — uses Azure OpenAI to generate plain-English case summaries.
This is ASSISTIVE ONLY. It does not make decisions or evaluate rules.
All decision logic is deterministic and handled by the rules engine.
"""
from typing import Optional

import structlog

from src.audit.masking import mask_prompt
from src.config import get_settings
from src.tools.risk_scoring import determine_risk_band

logger = structlog.get_logger(__name__)


def _build_summary_prompt(
    application_type: str,
    risk_score: int,
    confidence_score: float,
    outcome: str,
    reasons: list,
    triggered_rules: list,
    sanctions_hit: bool,
    pep_hit: bool,
) -> str:
    return f"""You are a KYC compliance assistant. Summarise the following case findings in 3-5 clear sentences for a human reviewer.

Application type: {application_type}
Risk score: {risk_score}/100
Confidence score: {confidence_score:.2f}
Recommended outcome: {outcome}
Triggered rules: {', '.join(triggered_rules) if triggered_rules else 'None'}
Sanctions hit: {sanctions_hit}
PEP hit: {pep_hit}
Decision reasons:
{chr(10).join(f'- {r}' for r in reasons)}

Write a concise, factual summary. Do not make a final decision. Do not add information not present above.
"""


async def generate_case_summary(
    application_type: str,
    risk_score: int,
    confidence_score: float,
    outcome: str,
    reasons: list,
    triggered_rules: list,
    sanctions_hit: bool = False,
    pep_hit: bool = False,
) -> str:
    """
    Generate a plain-English summary of the KYC case findings.
    Falls back to a deterministic summary if LLM is unavailable.
    """
    settings = get_settings()

    if settings.offline_demo_mode or not settings.llm_available:
        return _fallback_summary(
            application_type, risk_score, confidence_score, outcome, reasons
        )

    try:
        from openai import AsyncAzureOpenAI

        client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_key=settings.azure_openai_api_key,
            api_version=settings.azure_openai_api_version,
        )

        prompt = _build_summary_prompt(
            application_type, risk_score, confidence_score, outcome,
            reasons, triggered_rules, sanctions_hit, pep_hit
        )

        # Log masked prompt for audit
        logger.info("llm_prompt_sent", masked_prompt=mask_prompt(prompt[:200]))

        response = await client.chat.completions.create(
            model=settings.azure_openai_deployment,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
            temperature=0.2,
        )

        summary = response.choices[0].message.content.strip()
        logger.info("llm_response_received", summary_length=len(summary))
        return summary

    except Exception as e:
        logger.warning("llm_summary_failed", error=str(e))
        return _fallback_summary(
            application_type, risk_score, confidence_score, outcome, reasons
        )


def _fallback_summary(
    application_type: str,
    risk_score: int,
    confidence_score: float,
    outcome: str,
    reasons: list,
) -> str:
    """Deterministic fallback summary when LLM is unavailable."""
    risk_band = determine_risk_band(risk_score)
    reason_text = "; ".join(reasons[:3]) if reasons else "No adverse findings"
    return (
        f"This {application_type} application has been assessed with a risk score of {risk_score}/100 "
        f"({risk_band} risk) and a confidence score of {confidence_score:.2f}. "
        f"The recommended outcome is {outcome}. "
        f"Key findings: {reason_text}. "
        f"This summary was generated deterministically (LLM unavailable)."
    )
