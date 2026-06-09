"""
Notification dispatcher for review queue alerts.
Supports Teams and Slack webhooks.
"""
import httpx
import structlog

from src.config import get_settings

logger = structlog.get_logger(__name__)


async def notify_review_required(application_reference: str, reason: str, risk_score: int) -> None:
    """Send a notification when a case is routed to human review."""
    settings = get_settings()
    message = (
        f"🔍 KYC Review Required\n"
        f"Reference: {application_reference}\n"
        f"Risk Score: {risk_score}/100\n"
        f"Reason: {reason}"
    )

    if settings.teams_webhook_url:
        await _send_teams(settings.teams_webhook_url, message)

    if settings.slack_webhook_url:
        await _send_slack(settings.slack_webhook_url, message)


async def _send_teams(webhook_url: str, message: str) -> None:
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "summary": "KYC Review Required",
        "themeColor": "FF6600",
        "text": message,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(webhook_url, json=payload)
            resp.raise_for_status()
    except Exception as e:
        logger.warning("teams_notification_failed", error=str(e))


async def _send_slack(webhook_url: str, message: str) -> None:
    payload = {"text": message}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(webhook_url, json=payload)
            resp.raise_for_status()
    except Exception as e:
        logger.warning("slack_notification_failed", error=str(e))
