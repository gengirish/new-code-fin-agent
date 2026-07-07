"""Ingestion API and worker integration tests."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import set_org_context
from quorum.repositories.ingestion_run import IngestionRunRepository
from quorum.workers.tasks import ingest_ticker_task
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

pytestmark = pytest.mark.integration

RUNS_PATH = "/api/v1/ingestion/runs"


@pytest.mark.asyncio
async def test_viewer_cannot_post_ingestion_run(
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
        RUNS_PATH,
        json={"ticker": "AAPL"},
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_post_ingestion_run_creates_run_and_evidence(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    ingestion_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quorum.api.v1.ingestion.enqueue_ingestion_job",
        AsyncMock(return_value=None),
    )

    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    create_response = await async_client.post(
        RUNS_PATH,
        json={"ticker": "AAPL", "sources": ["yahoo_finance", "sec_edgar", "news"]},
        headers=headers,
    )

    assert create_response.status_code == 202
    run_id = create_response.json()["run_id"]

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run_repo = IngestionRunRepository()
        run = await run_repo.get_by_id(session, UUID(run_id))
        assert run is not None
        assert run.ticker_symbol == "AAPL"
        assert run.status == "pending"

    await ingest_ticker_task(
        {},
        run_id,
        str(org_a.id),
        "AAPL",
        ["yahoo_finance", "sec_edgar", "news"],
    )

    status_response = await async_client.get(
        f"{RUNS_PATH}/{run_id}",
        headers=headers,
    )
    assert status_response.status_code == 200
    status_body = status_response.json()
    assert status_body["id"] == run_id
    assert status_body["ticker_symbol"] == "AAPL"
    assert status_body["status"] in {"completed", "partial"}
    assert status_body["stats"]["inserted"]["evidence"] > 0

    evidence_response = await async_client.get(
        f"{RUNS_PATH}/{run_id}/evidence",
        headers=headers,
    )
    assert evidence_response.status_code == 200
    evidence_rows = evidence_response.json()
    assert len(evidence_rows) > 0
    for row in evidence_rows:
        assert row["source_ref"]
        assert row["span"]


@pytest.mark.asyncio
async def test_batch_get_evidence_by_ids(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    ingestion_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quorum.api.v1.ingestion.enqueue_ingestion_job",
        AsyncMock(return_value=None),
    )

    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    create_response = await async_client.post(
        RUNS_PATH,
        json={"ticker": "MSFT", "sources": ["yahoo_finance"]},
        headers=headers,
    )
    assert create_response.status_code == 202
    run_id = create_response.json()["run_id"]

    await ingest_ticker_task(
        {},
        run_id,
        str(org_a.id),
        "MSFT",
        ["yahoo_finance"],
    )

    list_response = await async_client.get(
        f"{RUNS_PATH}/{run_id}/evidence",
        headers=headers,
    )
    assert list_response.status_code == 200
    all_evidence = list_response.json()
    assert len(all_evidence) >= 1

    sample_ids = [row["id"] for row in all_evidence[:2]]
    batch_response = await async_client.post(
        "/api/v1/ingestion/evidence/batch",
        json={"ids": sample_ids},
        headers=headers,
    )
    assert batch_response.status_code == 200
    batch_rows = batch_response.json()
    assert len(batch_rows) == len(sample_ids)
    returned_ids = {row["id"] for row in batch_rows}
    assert returned_ids == set(sample_ids)
    for row in batch_rows:
        assert row["source_type"]
        assert row["source_ref"]
        assert row["content"]
        assert "retrieved_at" in row
