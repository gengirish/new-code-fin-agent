"""Email client provider selection tests."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from quorum.config import Settings
from quorum.infra.email_client import EmailClient, EmailResult

pytestmark = pytest.mark.unit


def test_provider_agentmail_when_configured() -> None:
    settings = Settings(agentmail_api_key="am_test")
    client = EmailClient(settings=settings)
    assert client.provider == "agentmail"


def test_provider_webhook_when_agentmail_unset() -> None:
    settings = Settings(
        agentmail_api_key="",
        alert_webhook_url="https://hooks.example.com/slack",
    )
    client = EmailClient(settings=settings)
    assert client.provider == "webhook"


def test_provider_stub_when_unconfigured() -> None:
    settings = Settings(agentmail_api_key="", alert_webhook_url="")
    client = EmailClient(settings=settings)
    assert client.provider == "stub"


@pytest.mark.asyncio
async def test_send_report_uses_agentmail_when_configured() -> None:
    settings = Settings(
        agentmail_api_key="am_test",
        agentmail_inbox_id="reports@test.agentmail.to",
    )
    client = EmailClient(settings=settings)

    with patch.object(
        client,
        "_send_via_agentmail",
        return_value=EmailResult(provider="agentmail", message_id="msg-1"),
    ) as mock_send:
        result = await client.send_report(
            to_email="analyst@firm.com",
            subject="Quorum report — AAPL",
            html_body="<p>Report attached.</p>",
            pdf_bytes=b"%PDF-1.4",
            filename="quorum-report-aapl.pdf",
        )

    mock_send.assert_awaited_once()
    assert result.provider == "agentmail"


@pytest.mark.asyncio
async def test_send_report_uses_webhook_when_agentmail_unset() -> None:
    settings = Settings(
        agentmail_api_key="",
        alert_webhook_url="https://hooks.example.com/slack",
    )
    client = EmailClient(settings=settings)

    with patch.object(
        client,
        "_send_via_webhook",
        return_value=EmailResult(provider="webhook", message_id="webhook"),
    ) as mock_send:
        result = await client.send_report(
            to_email="analyst@firm.com",
            subject="Quorum report — AAPL",
            html_body="<p>Report attached.</p>",
            pdf_bytes=b"%PDF-1.4",
            filename="quorum-report-aapl.pdf",
            download_url="https://api.example.com/reports/1/download",
        )

    mock_send.assert_awaited_once()
    assert result.provider == "webhook"


@pytest.mark.asyncio
async def test_send_report_stub_when_no_keys() -> None:
    client = EmailClient(settings=Settings(agentmail_api_key="", alert_webhook_url=""))
    result = await client.send_report(
        to_email="analyst@firm.com",
        subject="Test",
        html_body="<p>Hi</p>",
        pdf_bytes=b"%PDF",
        filename="report.pdf",
    )
    assert result.provider == "stub"


def test_resolve_agentmail_uses_configured_inbox_id() -> None:
    settings = Settings(
        agentmail_api_key="am_test",
        agentmail_inbox_id="reports@custom.domain",
    )
    client = EmailClient(settings=settings)
    mock_am = MagicMock()
    inbox_id = client._resolve_agentmail_inbox(mock_am)
    assert inbox_id == "reports@custom.domain"
    mock_am.inboxes.list.assert_not_called()
