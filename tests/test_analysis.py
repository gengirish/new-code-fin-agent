"""Analysis API and worker integration tests."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import set_org_context
from quorum.workers.tasks import ingest_ticker_task, run_analysis_task
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

pytestmark = pytest.mark.integration

ANALYSIS_RUNS_PATH = "/api/v1/analysis/runs"
INGESTION_RUNS_PATH = "/api/v1/ingestion/runs"


@pytest.mark.asyncio
async def test_viewer_cannot_post_analysis_run(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    viewer_clerk_sub = uuid4()
    async with session_factory() as session:
        viewer = User(
            email=f"viewer-{uuid4().hex[:8]}@test.quorum",
            full_name="Viewer User",
            clerk_user_id=str(viewer_clerk_sub),
        )
        session.add(viewer)
        await session.flush()
        await set_org_context(session, org_a.id)
        session.add(Membership(org_id=org_a.id, user_id=viewer.id, role=Role.VIEWER))
        await session.commit()

    headers = dev_auth_header(org_a.id, Role.VIEWER, viewer.email, user_id=viewer_clerk_sub)
    response = await async_client.post(
        ANALYSIS_RUNS_PATH,
        json={"ticker": "AAPL"},
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_post_analysis_run_creates_run_with_claims_and_evidence(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    ingestion_stub_env: None,
    analysis_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    monkeypatch.setattr(
        "quorum.api.v1.ingestion.enqueue_ingestion_job",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "quorum.api.v1.analysis.enqueue_analysis_job",
        AsyncMock(return_value=None),
    )

    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    ingestion_response = await async_client.post(
        INGESTION_RUNS_PATH,
        json={"ticker": "AAPL", "sources": ["yahoo_finance", "sec_edgar", "news"]},
        headers=headers,
    )
    assert ingestion_response.status_code == 202
    ingestion_run_id = ingestion_response.json()["run_id"]

    await ingest_ticker_task(
        {},
        ingestion_run_id,
        str(org_a.id),
        "AAPL",
        ["yahoo_finance", "sec_edgar", "news"],
    )

    create_response = await async_client.post(
        ANALYSIS_RUNS_PATH,
        json={"ticker": "AAPL"},
        headers=headers,
    )
    assert create_response.status_code == 202
    run_id = create_response.json()["run_id"]

    status_response = await async_client.get(
        f"{ANALYSIS_RUNS_PATH}/{run_id}",
        headers=headers,
    )
    assert status_response.status_code == 200
    pending_body = status_response.json()
    assert pending_body["id"] == run_id
    assert pending_body["ticker_symbol"] == "AAPL"
    assert pending_body["status"] == "pending"
    assert pending_body["mode"] == "stub"

    await run_analysis_task({}, run_id, str(org_a.id), "AAPL")

    completed_response = await async_client.get(
        f"{ANALYSIS_RUNS_PATH}/{run_id}",
        headers=headers,
    )
    assert completed_response.status_code == 200
    completed_body = completed_response.json()
    assert completed_body["status"] == "completed"
    assert completed_body["mode"] == "stub"
    assert completed_body["conviction"] is not None

    claims_response = await async_client.get(
        f"{ANALYSIS_RUNS_PATH}/{run_id}/claims",
        headers=headers,
    )
    assert claims_response.status_code == 200
    claims = claims_response.json()
    assert len(claims) > 0
    for claim in claims:
        assert claim["text"]
        assert claim["agent"]
        assert claim["evidence_ids"]


@pytest.mark.asyncio
async def test_list_analysis_runs_and_timeline(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    ingestion_stub_env: None,
    analysis_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    monkeypatch.setattr(
        "quorum.api.v1.ingestion.enqueue_ingestion_job",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "quorum.api.v1.analysis.enqueue_analysis_job",
        AsyncMock(return_value=None),
    )

    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    ingestion_response = await async_client.post(
        INGESTION_RUNS_PATH,
        json={"ticker": "MSFT", "sources": ["yahoo_finance", "sec_edgar", "news"]},
        headers=headers,
    )
    assert ingestion_response.status_code == 202
    await ingest_ticker_task(
        {},
        ingestion_response.json()["run_id"],
        str(org_a.id),
        "MSFT",
        ["yahoo_finance", "sec_edgar", "news"],
    )

    create_response = await async_client.post(
        ANALYSIS_RUNS_PATH,
        json={"ticker": "MSFT"},
        headers=headers,
    )
    assert create_response.status_code == 202
    run_id = create_response.json()["run_id"]
    await run_analysis_task({}, run_id, str(org_a.id), "MSFT")

    list_response = await async_client.get(ANALYSIS_RUNS_PATH, headers=headers)
    assert list_response.status_code == 200
    list_body = list_response.json()
    assert list_body["total"] >= 1
    assert any(item["id"] == run_id for item in list_body["items"])

    timeline_response = await async_client.get(
        f"{ANALYSIS_RUNS_PATH}/{run_id}/timeline",
        headers=headers,
    )
    assert timeline_response.status_code == 200
    timeline = timeline_response.json()
    assert any(event["type"] == "agent_step" for event in timeline)
    analyst_steps = [e for e in timeline if e["type"] == "agent_step"]
    assert any(step.get("transcript") for step in analyst_steps)
    assert any(event["type"] == "debate" for event in timeline)
    assert timeline[-1]["type"] == "run_complete"
