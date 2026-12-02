"""Email notification service via Resend with safe log fallback."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from drivbd_api.config import Settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


class NotificationService:
    """Send transactional emails via Resend REST API or log safely in dev/test."""

    def __init__(self, settings: Settings) -> None:
        self.resend_api_key = settings.resend_api_key
        self.email_from = settings.email_from

    async def send_email(self, to: str, subject: str, html: str) -> dict[str, Any]:
        if not self.resend_api_key:
            logger.info("RESEND_API_KEY unset; skipping email to %s (%s)", to, subject)
            return {"sent": False, "mode": "log_fallback"}

        payload = {
            "from": self.email_from,
            "to": [to],
            "subject": subject,
            "html": html,
        }
        headers = {
            "Authorization": f"Bearer {self.resend_api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(RESEND_API_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        return {"sent": True, "mode": "resend", "id": data.get("id")}

    async def send_magic_link(self, email: str, magic_url: str) -> dict[str, Any]:
        subject = "Sign in to DrivBD"
        html = (
            "<p>Click the link below to sign in to DrivBD. "
            "This link expires in 15 minutes.</p>"
            f'<p><a href="{magic_url}">Sign in to DrivBD</a></p>'
        )
        return await self.send_email(to=email, subject=subject, html=html)
