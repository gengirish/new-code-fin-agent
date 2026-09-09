"""Report generation and download tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from quorum.domain.enums import Role
from quorum.domain.models import AnalysisRun, Report
from quorum.infra.storage import StorageClient
from quorum.services.report_service import ReportService

from tests.conftest import dev_auth_header


class _StubStorage(StorageClient):
    @property
    def is_configured(self) -> bool:
        return False


def _report_row(*, storage_url: str = "stub://local/org/run/report.html") -> Report:
    now = datetime.now(UTC)
    return Report(
        id=uuid4(),
        org_id=uuid4(),
        analysis_run_id=uuid4(),
        storage_url=storage_url,
        format="html",
        expires_at=now + timedelta(days=7),
        watermark="Not investment advice",
        created_at=now,
    )


@pytest.mark.unit
def test_download_url_uses_api_path_when_storage_stub() -> None:
    service = ReportService(storage=_StubStorage())
    report = _report_row()

    url = service._download_url(report)

    assert url == f"/api/v1/reports/{report.id}/download"


@pytest.mark.unit
def test_download_url_uses_api_path_when_r2_unconfigured_even_with_s3_url() -> None:
    service = ReportService(storage=_StubStorage())
    report = _report_row(storage_url="s3://quorum-reports/org/run/report.html")

    url = service._download_url(report)

    assert url == f"/api/v1/reports/{report.id}/download"


@pytest.mark.unit
def test_download_url_uses_presigned_url_when_r2_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _R2Storage(StorageClient):
        @property
        def is_configured(self) -> bool:
            return True

        def signed_url(self, key: str, *, expires_in: int = 3600) -> str:
            return f"https://r2.example.com/{key}?sig=abc"

    service = ReportService(storage=_R2Storage())
    report = _report_row(storage_url="s3://quorum-reports/org/run/report.html")

    url = service._download_url(report)

    assert url == "https://r2.example.com/org/run/report.html?sig=abc"


@pytest.mark.integration
def test_download_report_endpoint_returns_html(
    client: TestClient,
    migrated_db: str,
) -> None:
    org_id = uuid4()
    run_id = uuid4()
    report_id = uuid4()
    headers = dev_auth_header(org_id, Role.ANALYST, f"reports-{uuid4().hex[:8]}@test.quorum")

    from quorum.config import get_settings
    from quorum.infra.db import get_session_factory

    factory = get_session_factory(get_settings())
    now = datetime.now(UTC)

    async def _seed() -> None:
        async with factory() as session:
            from quorum.infra.db import set_org_context

            await set_org_context(session, org_id)
            session.add(
                AnalysisRun(
                    id=run_id,
                    org_id=org_id,
                    ticker_symbol="AAPL",
                    status="completed",
                    mode="stub",
                    prompt_version="v1",
                    conviction=0.72,
                    completed_at=now,
                )
            )
            session.add(
                Report(
                    id=report_id,
                    org_id=org_id,
                    analysis_run_id=run_id,
                    storage_url=f"stub://local/{org_id}/{run_id}/report.html",
                    format="html",
                    expires_at=now + timedelta(days=7),
                    watermark="Not investment advice",
                    created_at=now,
                )
            )
            await session.commit()

    import asyncio

    asyncio.run(_seed())

    response = client.get(f"/api/v1/reports/{report_id}/download", headers=headers)

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Investment Thesis" in response.text
    assert "attachment" in response.headers.get("content-disposition", "")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_report_allows_awaiting_review() -> None:
    org_id = uuid4()
    run_id = uuid4()
    now = datetime.now(UTC)
    run = AnalysisRun(
        id=run_id,
        org_id=org_id,
        ticker_symbol="AAPL",
        status="awaiting_review",
        mode="live",
        prompt_version="v1",
        conviction=0.65,
        completed_at=None,
    )

    session = AsyncMock()
    session.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
    run_repo = MagicMock()
    run_repo.get_by_id = AsyncMock(return_value=run)
    claim_repo = MagicMock()
    claim_repo.list_by_run = AsyncMock(return_value=[])
    debate_repo = MagicMock()
    debate_repo.list_by_run = AsyncMock(return_value=[])
    report_repo = MagicMock()
    report_repo.create = AsyncMock(
        return_value=Report(
            id=uuid4(),
            org_id=org_id,
            analysis_run_id=run_id,
            storage_url="stub://local/x/report.pdf",
            format="pdf",
            expires_at=now + timedelta(days=7),
            watermark="Not investment advice",
            created_at=now,
        )
    )

    storage = _StubStorage()
    storage.upload = AsyncMock(return_value="stub://local/x/report.pdf")  # type: ignore[method-assign]

    service = ReportService(
        report_repo=report_repo,
        run_repo=run_repo,
        claim_repo=claim_repo,
        debate_repo=debate_repo,
        storage=storage,
    )

    report = await service.generate_report(session, org_id, run_id, format="pdf")

    assert report.format == "pdf"
    report_repo.create.assert_awaited_once()
    assert "DRAFT" in _render_html_for_test(run)


def _render_html_for_test(run: AnalysisRun) -> str:
    from quorum.services.report_service import _render_html

    return _render_html(run, [], [])


@pytest.mark.unit
def test_normalize_email_rejects_clerk_placeholder_address() -> None:
    from fastapi import HTTPException
    from quorum.api.v1.reports import _normalize_email

    with pytest.raises(HTTPException) as exc_info:
        _normalize_email("user_3G7zX0tDAomqFIcLnR3qXIJRQYN@users.clerk")

    assert exc_info.value.status_code == 422
    assert "No deliverable email" in exc_info.value.detail
    assert _normalize_email("pm@fund.com") == "pm@fund.com"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_report_email_task_skips_placeholder_address() -> None:
    from quorum.workers.tasks import send_report_email_task

    result = await send_report_email_task({}, str(uuid4()), str(uuid4()), "user_1@users.clerk")

    assert result["status"] == "skipped"
    assert result["reason"] == "placeholder_email"


@pytest.mark.unit
def test_clerk_client_extracts_primary_email() -> None:
    from quorum.infra.clerk_client import _extract_primary_email

    payload = {
        "primary_email_address_id": "idn_2",
        "email_addresses": [
            {"id": "idn_1", "email_address": "old@fund.com"},
            {"id": "idn_2", "email_address": "pm@fund.com"},
        ],
    }
    assert _extract_primary_email(payload) == "pm@fund.com"
    assert _extract_primary_email({"email_addresses": []}) is None
    assert _extract_primary_email({}) is None
