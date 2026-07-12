"""Transactional email — AgentMail (social-media-agency), webhook fallback, stub."""

from __future__ import annotations

import asyncio
import base64
import logging
from dataclasses import dataclass
from functools import lru_cache

import httpx

from quorum.config import Settings, get_settings

logger = logging.getLogger(__name__)

_SYSTEM_INBOX_USERNAME = "reports"
_SYSTEM_INBOX_CLIENT_ID = "quorum-system-reports"


@dataclass(frozen=True)
class EmailResult:
    provider: str
    message_id: str | None = None


class EmailClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._agentmail_inbox_id: str | None = None

    @property
    def provider(self) -> str:
        if self._agentmail_configured():
            return "agentmail"
        if self._webhook_configured():
            return "webhook"
        return "stub"

    @property
    def is_configured(self) -> bool:
        return self.provider != "stub"

    def _agentmail_configured(self) -> bool:
        return bool((self._settings.agentmail_api_key or "").strip())

    def _webhook_configured(self) -> bool:
        return bool((self._settings.alert_webhook_url or "").strip())

    async def send_report(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        pdf_bytes: bytes,
        filename: str,
        download_url: str | None = None,
    ) -> EmailResult:
        if self._agentmail_configured():
            return await self._send_via_agentmail(
                to_email=to_email,
                subject=subject,
                html_body=html_body,
                pdf_bytes=pdf_bytes,
                filename=filename,
            )

        if self._webhook_configured():
            return await self._send_via_webhook(
                to_email=to_email,
                subject=subject,
                filename=filename,
                download_url=download_url,
            )

        logger.info(
            "email stub: would send report to=%s subject=%s attachment=%s bytes=%d",
            to_email,
            subject,
            filename,
            len(pdf_bytes),
        )
        return EmailResult(provider="stub", message_id="stub")

    async def _send_via_webhook(
        self,
        *,
        to_email: str,
        subject: str,
        filename: str,
        download_url: str | None,
    ) -> EmailResult:
        webhook_url = (self._settings.alert_webhook_url or "").strip()
        link = download_url or "(download via Quorum War Room)"
        text = (
            f"{subject}\n"
            f"Requested for: {to_email}\n"
            f"Attachment: {filename}\n"
            f"Download: {link}"
        )
        payload = {
            "text": text,
            "event": "report_delivery",
            "to_email": to_email,
            "subject": subject,
            "filename": filename,
            "download_url": download_url,
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(webhook_url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError:
            logger.exception("report webhook delivery failed to=%s", to_email)
            raise

        logger.info("report webhook delivered to=%s", to_email)
        return EmailResult(provider="webhook", message_id="webhook")

    async def _send_via_agentmail(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        pdf_bytes: bytes,
        filename: str,
    ) -> EmailResult:
        return await asyncio.to_thread(
            self._send_via_agentmail_sync,
            to_email,
            subject,
            html_body,
            pdf_bytes,
            filename,
        )

    def _send_via_agentmail_sync(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        pdf_bytes: bytes,
        filename: str,
    ) -> EmailResult:
        import agentmail

        client = agentmail.AgentMail(api_key=self._settings.agentmail_api_key)
        inbox_id = self._resolve_agentmail_inbox(client)
        plain_body = _html_to_plain(html_body)

        message = client.inboxes.messages.send(
            inbox_id=inbox_id,
            to=to_email,
            subject=subject,
            text=plain_body,
            html=html_body,
            attachments=[
                {
                    "content": base64.b64encode(pdf_bytes).decode("ascii"),
                    "filename": filename,
                    "content_type": "application/pdf",
                }
            ],
            labels=["quorum-report", "investment-thesis"],
        )
        message_id = getattr(message, "message_id", None) or getattr(message, "id", None)
        logger.info("AgentMail report sent to=%s inbox=%s", to_email, inbox_id)
        return EmailResult(provider="agentmail", message_id=str(message_id) if message_id else None)

    def _resolve_agentmail_inbox(self, client: object) -> str:
        if self._agentmail_inbox_id:
            return self._agentmail_inbox_id

        configured = (self._settings.agentmail_inbox_id or "").strip()
        if configured:
            self._agentmail_inbox_id = configured
            return configured

        inboxes = client.inboxes.list()  # type: ignore[attr-defined]
        for inbox in inboxes:
            username = getattr(inbox, "username", None)
            inbox_id = getattr(inbox, "inbox_id", None) or getattr(inbox, "id", None)
            if username == _SYSTEM_INBOX_USERNAME and inbox_id:
                self._agentmail_inbox_id = str(inbox_id)
                return self._agentmail_inbox_id

        domain = (self._settings.agentmail_domain or "agentmail.to").strip()
        created = client.inboxes.create(  # type: ignore[attr-defined]
            username=_SYSTEM_INBOX_USERNAME,
            domain=domain,
            display_name="Quorum Reports",
            client_id=_SYSTEM_INBOX_CLIENT_ID,
        )
        inbox_id = getattr(created, "inbox_id", None) or getattr(created, "id", None)
        if not inbox_id:
            msg = "AgentMail inbox create returned no inbox_id"
            raise RuntimeError(msg)
        self._agentmail_inbox_id = str(inbox_id)
        logger.info("Created AgentMail reports inbox: %s", self._agentmail_inbox_id)
        return self._agentmail_inbox_id


def _html_to_plain(html_body: str) -> str:
    """Minimal HTML → plain text for AgentMail text part."""
    import re

    text = re.sub(r"<br\s*/?>", "\n", html_body, flags=re.I)
    text = re.sub(r"</p>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@lru_cache
def get_email_client() -> EmailClient:
    return EmailClient()
