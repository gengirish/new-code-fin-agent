"""Flywheel integration tests — decisions, journal, calibration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import AnalysisRun, Decision, Membership, Organization, User
from quorum.infra.db import set_org_context
from quorum.repositories.decision import DecisionRepository
from quorum.services.memory_service import MemoryService
from quorum.workers.tasks import (
    generate_lesson_task,
    ingest_ticker_task,
    measure_outcomes_task,
    run_analysis_task,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

pytestmark = pytest.mark.integration

JOURNAL_DECISIONS_PATH = "/api/v1/journal/decisions"
JOURNAL_CALIBRATION_PATH = "/api/v1/journal/calibration"
ANALYSIS_RUNS_PATH = "/api/v1/analysis/runs"
INGESTION_RUNS_PATH = "/api/v1/ingestion/runs"


@pytest.mark.asyncio
async def test_analysis_run_creates_decision(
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
    await ingest_ticker_task(
        {},
        ingestion_response.json()["run_id"],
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

    await run_analysis_task({}, run_id, str(org_a.id), "AAPL")

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision_repo = DecisionRepository()
        decision = await decision_repo.get_by_run_id(session, UUID(run_id), org_id=org_a.id)
        assert decision is not None
        assert decision.ticker == "AAPL"
        assert decision.action
        assert decision.thesis_summary


@pytest.mark.asyncio
async def test_journal_lists_decisions(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.VIEWER,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id,
            ticker_symbol="MSFT",
            status="completed",
            prompt_version="v1",
        )
        session.add(run)
        await session.flush()
        session.add(
            Decision(
                org_id=org_a.id,
                analysis_run_id=run.id,
                ticker="MSFT",
                action="buy",
                conviction=0.75,
                thesis_summary="Stub thesis for MSFT overweight.",
                dissent_summary="Bear case noted.",
                decided_at=datetime.now(UTC) - timedelta(days=40),
            )
        )
        await session.commit()

    response = await async_client.get(JOURNAL_DECISIONS_PATH, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert len(body["items"]) >= 1
    assert body["items"][0]["decision"]["ticker"] == "MSFT"


@pytest.mark.asyncio
async def test_calibration_stats_stub(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.VIEWER,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    decision_id: UUID
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id,
            ticker_symbol="NVDA",
            status="completed",
            prompt_version="v1",
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="NVDA",
            action="buy",
            conviction=0.8,
            thesis_summary="Stub NVDA thesis.",
            decided_at=datetime.now(UTC) - timedelta(days=40),
        )
        session.add(decision)
        await session.flush()
        decision_id = decision.id

        service = MemoryService()
        await service.measure_outcomes(session, org_a.id, decision_id)
        await session.commit()

    await measure_outcomes_task({}, str(decision_id), str(org_a.id))
    await generate_lesson_task({}, str(decision_id), str(org_a.id))

    response = await async_client.get(JOURNAL_CALIBRATION_PATH, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert "hit_rate" in body
    assert "by_horizon" in body
    assert "rolling_30d_accuracy" in body
    assert body["total_outcomes"] >= 1

    detail_response = await async_client.get(
        f"{JOURNAL_DECISIONS_PATH}/{decision_id}",
        headers=headers,
    )
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["decision"]["ticker"] == "NVDA"
    assert len(detail["outcomes"]) >= 1
    assert detail["lesson"] is not None


@pytest.mark.asyncio
async def test_ship_decision_persists_destination(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    analyst_headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    decision_id: UUID
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id,
            ticker_symbol="GOOG",
            status="completed",
            prompt_version="v1",
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="GOOG",
            action="buy",
            conviction=0.65,
            thesis_summary="Stub GOOG thesis.",
            decided_at=datetime.now(UTC),
        )
        session.add(decision)
        await session.flush()
        decision_id = decision.id
        await session.commit()

    response = await async_client.post(
        f"{JOURNAL_DECISIONS_PATH}/{decision_id}/ship",
        json={"destination": "ic"},
        headers=analyst_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["decision"]["shipped_to"] == "ic"
    assert body["decision"]["shipped_at"] is not None

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision_repo = DecisionRepository()
        stored = await decision_repo.get_by_id(session, decision_id, org_id=org_a.id)
        assert stored is not None
        assert stored.shipped_to == "ic"
        assert stored.shipped_at is not None
