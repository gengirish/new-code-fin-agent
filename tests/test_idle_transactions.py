"""No transaction may stay open across slow work.

Production runs on Neon behind NullPool: a session held across the analysis graph
sat idle-in-transaction through every LLM call until the server dropped its
connection, and the next write failed with "the underlying connection is closed"
(run c31faba4, 2026-09-11). These tests force the same drop locally with a short
``idle_in_transaction_session_timeout`` on a NullPool engine, and exercise the
real code paths across a gap longer than that timeout.

The org-context tests assert ``current_setting`` directly rather than relying on
RLS to reject a write, because the local ``quorum`` role is a superuser and
bypasses RLS entirely.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi.responses import StreamingResponse
from quorum.api.v1.analysis import stream_analysis_run
from quorum.domain.auth import OrgContext
from quorum.domain.models import AgentStep, AnalysisRun, IngestionRun, Organization
from quorum.infra.db import make_session_factory, set_org_context
from quorum.ingestion.orchestrator import IngestionOrchestratorResult
from quorum.services.analysis_service import AnalysisService
from quorum.services.ingestion_service import IngestionService
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

IDLE_TIMEOUT_MS = 1500
# Longer than the timeout: the stand-in for an LLM call or a slow vendor.
SLOW_WORK_SECONDS = 2.5


@pytest_asyncio.fixture
async def idle_engine(migrated_db: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        migrated_db,
        poolclass=NullPool,
        connect_args={
            "server_settings": {"idle_in_transaction_session_timeout": str(IDLE_TIMEOUT_MS)}
        },
    )
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def idle_factory(idle_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return make_session_factory(idle_engine)


async def _seed_run(factory: async_sessionmaker[AsyncSession]) -> tuple[UUID, UUID]:
    async with factory() as session:
        org = Organization(name="Idle Org", slug=f"idle-{uuid4().hex[:12]}")
        session.add(org)
        await session.flush()
        await set_org_context(session, org.id)
        run = AnalysisRun(org_id=org.id, ticker_symbol="AAPL", prompt_version="v1", config={})
        session.add(run)
        await session.commit()
        return org.id, run.id


def _slow_graph() -> MagicMock:
    graph = MagicMock()

    async def fake_astream(*_a: Any, **_k: Any):
        yield {"fundamentals_analyst": {"fundamentals_summary": "step one"}}
        await asyncio.sleep(SLOW_WORK_SECONDS)
        yield {"sentiment_analyst": {"sentiment_summary": "step two"}}

    graph.astream = fake_astream
    snapshot = MagicMock()
    snapshot.next = ()
    snapshot.values = {}
    graph.aget_state = AsyncMock(return_value=snapshot)
    return graph


@pytest.mark.asyncio
async def test_stream_graph_survives_an_llm_call_longer_than_the_idle_timeout(
    idle_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The production failure, reproduced: this raised InterfaceError before the fix."""
    org_id, run_id = await _seed_run(idle_factory)

    async with idle_factory() as session:
        # Opens a transaction, as execute_run's status write does before the graph.
        await set_org_context(session, org_id)
        await AnalysisService()._stream_graph(
            session=session,
            graph=_slow_graph(),
            graph_config={"configurable": {"thread_id": str(run_id)}},
            org_id=org_id,
            run_id=run_id,
            initial_state={"ticker": "AAPL"},
            redis_client=None,
            step_order=0,
            stop_at_interrupt=True,
        )
        await session.commit()

    async with idle_factory() as check:
        await set_org_context(check, org_id)
        steps = (
            (
                await check.execute(
                    select(AgentStep.agent_name)
                    .where(AgentStep.analysis_run_id == run_id)
                    .order_by(AgentStep.step_order)
                )
            )
            .scalars()
            .all()
        )
    assert steps == ["fundamentals_analyst", "sentiment_analyst"]


@pytest.mark.asyncio
async def test_org_context_survives_a_commit(
    idle_factory: async_sessionmaker[AsyncSession],
) -> None:
    """set_config(..., true) is transaction-local; the session hook must re-apply it."""
    org_id, _run_id = await _seed_run(idle_factory)

    async with idle_factory() as session:
        await set_org_context(session, org_id)
        await session.commit()
        # A brand-new transaction — on a brand-new connection, under NullPool.
        after = (
            await session.execute(text("SELECT current_setting('app.current_org_id', true)"))
        ).scalar()
    assert after == str(org_id)


@pytest.mark.asyncio
async def test_sessions_that_never_set_an_org_stay_unscoped(
    idle_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Cross-org cron queries (the nightly org listings) must not inherit a context."""
    async with idle_factory() as session:
        value = (
            await session.execute(text("SELECT current_setting('app.current_org_id', true)"))
        ).scalar()
    assert value in (None, "")


@pytest.mark.asyncio
async def test_ingest_ticker_holds_no_transaction_across_a_slow_vendor(
    idle_factory: async_sessionmaker[AsyncSession],
    ingestion_stub_env: None,
) -> None:
    org_id, _run_id = await _seed_run(idle_factory)

    class _SlowOrchestrator:
        async def fetch_ticker(self, ticker: str, _sources: list[str]) -> Any:
            await asyncio.sleep(SLOW_WORK_SECONDS)
            return IngestionOrchestratorResult(ticker=ticker, by_source={})

    ingestion_run_id = uuid4()
    async with idle_factory() as session:
        await IngestionService(orchestrator=_SlowOrchestrator()).ingest_ticker(
            session, org_id, "AAPL", ["news"], run_id=ingestion_run_id
        )
        await session.commit()

    async with idle_factory() as check:
        await set_org_context(check, org_id)
        row = await check.get(IngestionRun, ingestion_run_id)
    assert row is not None
    assert row.status != "pending"


@pytest.mark.asyncio
async def test_stream_route_ends_the_request_transaction_before_streaming() -> None:
    """Otherwise get_db's teardown commits on a connection idle for the whole stream."""
    db = AsyncMock()
    service = MagicMock()
    service.get_run = AsyncMock(return_value=object())
    org = OrgContext(org_id=uuid4(), user_id=uuid4(), role="analyst")

    async def _no_events(*_a: Any, **_k: Any):
        if False:  # pragma: no cover - makes this an empty async generator
            yield b""

    with (
        patch("quorum.api.v1.analysis.get_redis", return_value=object()),
        patch("quorum.api.v1.analysis.sse_run_stream", _no_events),
    ):
        response = await stream_analysis_run(uuid4(), org, db, object(), service)

    assert isinstance(response, StreamingResponse)
    db.commit.assert_awaited_once()


def _failing_service(stream_error: Exception) -> tuple[AnalysisService, AnalysisRun]:
    service = AnalysisService()
    run = AnalysisRun(
        id=uuid4(),
        org_id=uuid4(),
        ticker_symbol="AAPL",
        status="pending",
        mode="live",
        prompt_version="v1",
        config={},
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    service._run_repo.update_status = AsyncMock(return_value=run)
    service._evidence_repo.list_for_ticker = AsyncMock(return_value=[])
    service._memory_service.retrieve_relevant_lessons = AsyncMock(return_value=[])
    service._get_redis = lambda: None
    service._stream_graph = AsyncMock(side_effect=stream_error)
    return service, run


@pytest.mark.asyncio
async def test_execute_run_rolls_back_before_recording_the_real_error() -> None:
    service, run = _failing_service(RuntimeError("the vendor exploded"))
    session = AsyncMock()

    with (
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=MagicMock()),
        ),
        pytest.raises(RuntimeError, match="the vendor exploded"),
    ):
        await service.execute_run(session, run.org_id, run.id)

    session.rollback.assert_awaited()
    failed = service._run_repo.update_status.await_args_list[-1]
    assert failed.kwargs["status"] == "failed"
    assert failed.kwargs["error_message"] == "the vendor exploded"


@pytest.mark.asyncio
async def test_a_failed_status_write_never_masks_the_original_error() -> None:
    service, run = _failing_service(RuntimeError("the vendor exploded"))

    async def _status(_session: Any, _run_id: Any, **kwargs: Any) -> AnalysisRun:
        if kwargs.get("status") == "failed":
            raise ConnectionError("connection is closed")
        return run

    service._run_repo.update_status = AsyncMock(side_effect=_status)

    with (
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=MagicMock()),
        ),
        pytest.raises(RuntimeError, match="the vendor exploded"),
    ):
        await service.execute_run(AsyncMock(), run.org_id, run.id)
