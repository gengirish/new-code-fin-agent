"""QA D9 (a): the hourly auto-approval sweep against a real database, in stub mode."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from quorum.config import get_settings
from quorum.domain.approval import (
    AUTOPILOT_AUTO_APPROVED,
    AUTOPILOT_SOURCE,
    STUB_AUTO_APPROVED,
    STUB_AUTO_APPROVED_DISSENT,
)
from quorum.domain.enums import AuditAction
from quorum.domain.errors import ConflictError
from quorum.domain.models import Organization
from quorum.infra.db import set_org_context
from quorum.repositories.alert import AlertRepository
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.audit_log import AuditLogRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.repositories.watchlist import WatchlistRepository
from quorum.services.analysis_service import AnalysisService
from quorum.services.autopilot_approval_service import AutopilotApprovalService
from quorum.services.ingestion_service import IngestionService
from quorum.services.memory_service import MemoryService
from quorum.workers.autopilot_tasks import autopilot_auto_approve_task
from quorum.workers.tasks import DEFAULT_SOURCES, _build_orchestrator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.integration

Factory = async_sessionmaker[AsyncSession]


async def _paused_run(
    factory: Factory,
    org_id: UUID,
    *,
    ticker: str = "MSFT",
    source: str | None = AUTOPILOT_SOURCE,
    item_id: UUID | None = None,
    waited_hours: float = 25.0,
) -> UUID:
    """A stub run paused before the PM node, waiting ``waited_hours`` for review."""
    service = AnalysisService(settings=get_settings())
    async with factory() as session:
        run_id, _ = await service.create_run(
            session,
            org_id,
            ticker,
            source=source or "api",
            config={"watchlist_item_id": str(item_id)} if item_id else None,
        )
        await IngestionService(orchestrator=_build_orchestrator()).ingest_ticker(
            session, org_id, ticker, DEFAULT_SOURCES, run_id=uuid4()
        )
        await session.commit()
        run = await service.execute_run(session, org_id, run_id)
        assert run.status == "awaiting_review"
        await session.commit()
    async with factory() as session:
        await set_org_context(session, org_id)
        run = await AnalysisRunRepository().get_by_id(session, run_id, org_id=org_id)
        assert run is not None
        assert run.review_requested_at is not None
        run.review_requested_at = datetime.now(UTC) - timedelta(hours=waited_hours)
        if source is None:  # a pre-019 backlog row: no source, no review timestamp
            run.source = None
            run.review_requested_at = None
        await session.commit()
    return run_id


async def _run(factory: Factory, org_id: UUID, run_id: UUID):
    async with factory() as session:
        await set_org_context(session, org_id)
        return await AnalysisRunRepository().get_by_id(session, run_id, org_id=org_id)


@pytest.mark.asyncio
async def test_sweep_auto_approves_only_overdue_autopilot_runs(
    session_factory: Factory,
    org_a: Organization,
    analysis_stub_env: None,
    ingestion_stub_env: None,
) -> None:
    overdue = await _paused_run(session_factory, org_a.id, waited_hours=25)
    fresh = await _paused_run(session_factory, org_a.id, ticker="AAPL", waited_hours=1)
    manual = await _paused_run(
        session_factory, org_a.id, ticker="NVDA", source="api", waited_hours=48
    )
    backlog = await _paused_run(session_factory, org_a.id, ticker="AMZN", source=None)

    service = AutopilotApprovalService(settings=get_settings())
    async with session_factory() as session:
        due = await service.due_run_ids(session, org_a.id, datetime.now(UTC))
    assert due == [overdue]

    result = await autopilot_auto_approve_task({})
    assert result["status"] == "ok"
    assert result["approved"] >= 1

    run = await _run(session_factory, org_a.id, overdue)
    assert run.status == "completed"
    assert run.config["approval"]["kind"] == AUTOPILOT_AUTO_APPROVED
    assert 24.9 <= run.config["approval"]["hours_waited"] <= 25.2
    assert run.config["approval"]["window_hours"] == 24.0
    for untouched in (fresh, manual, backlog):
        assert (await _run(session_factory, org_a.id, untouched)).status == "awaiting_review"

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision = await DecisionRepository().get_by_run_id(session, overdue, org_id=org_a.id)
        reviews = await AuditLogRepository().list_for_resource(
            session, overdue, action=str(AuditAction.HITL_REVIEW_SUBMITTED), org_id=org_a.id
        )
    assert decision is not None
    assert decision.finalization_source == AUTOPILOT_AUTO_APPROVED
    assert "Human-in-the-loop" not in decision.dissent_summary
    assert len(reviews) == 1
    assert reviews[0].actor_user_id is None
    meta = reviews[0].metadata_
    assert meta["auto_approved"] is True
    assert meta["approval"] == AUTOPILOT_AUTO_APPROVED
    assert meta["action"] == decision.action


@pytest.mark.asyncio
async def test_a_run_claimed_by_a_reviewer_is_left_alone(
    session_factory: Factory,
    org_a: Organization,
    analysis_stub_env: None,
    ingestion_stub_env: None,
) -> None:
    run_id = await _paused_run(session_factory, org_a.id)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        assert await AnalysisRunRepository().claim_status(
            session, run_id, from_status="awaiting_review", to_status="running", org_id=org_a.id
        )
        await session.commit()

    service = AutopilotApprovalService(settings=get_settings())
    async with session_factory() as session:
        with pytest.raises(ConflictError):
            await service.approve(session, org_a.id, run_id, datetime.now(UTC))
    assert (await _run(session_factory, org_a.id, run_id)).status == "running"


@pytest.mark.asyncio
async def test_a_failed_approval_marks_the_run_failed_not_stuck(
    session_factory: Factory, org_a: Organization
) -> None:
    """Claimed, then the graph has no checkpoint to resume: the run must not stay running."""
    repo = AnalysisRunRepository()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = await repo.create(
            session, org_id=org_a.id, ticker_symbol="MSFT", config={}, source=AUTOPILOT_SOURCE
        )
        await repo.update_status(session, run.id, status="awaiting_review", org_id=org_a.id)
        run_id = run.id
        await session.commit()

    service = AutopilotApprovalService(settings=get_settings())
    async with session_factory() as session:
        with pytest.raises(ValueError, match="no pending graph interrupt"):
            await service.approve(session, org_a.id, run_id, datetime.now(UTC) + timedelta(days=2))
    run = await _run(session_factory, org_a.id, run_id)
    assert run.status == "failed"
    assert run.error_message.startswith("Auto-finalization failed")


@pytest.mark.asyncio
async def test_finalising_an_autopilot_run_raises_the_thesis_alert(
    session_factory: Factory,
    org_a: Organization,
    analysis_stub_env: None,
    ingestion_stub_env: None,
) -> None:
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        watchlists = WatchlistRepository()
        wl = await watchlists.create(session, org_id=org_a.id, name="Core")
        item = await watchlists.add_item(
            session, org_id=org_a.id, watchlist_id=wl.id, ticker_symbol="MSFT"
        )
        prior = await AnalysisRunRepository().create(
            session, org_id=org_a.id, ticker_symbol="MSFT", config={}
        )
        await AnalysisRunRepository().update_status(
            session, prior.id, status="completed", conviction=-0.9, org_id=org_a.id
        )
        item_id = item.id
        await session.commit()

    run_id = await _paused_run(session_factory, org_a.id, item_id=item_id)
    service = AutopilotApprovalService(settings=get_settings())
    async with session_factory() as session:
        await service.approve(session, org_a.id, run_id, datetime.now(UTC))
        await session.commit()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        alerts = await AlertRepository().list_for_org(session, org_a.id)
    assert [a.analysis_run_id for a in alerts] == [run_id]
    assert alerts[0].watchlist_item_id == item_id


@pytest.mark.asyncio
async def test_stub_auto_resume_is_labelled_machine_approved(
    session_factory: Factory,
    org_a: Organization,
    analysis_stub_env: None,
    ingestion_stub_env: None,
) -> None:
    run_id = await _paused_run(session_factory, org_a.id, source="api", waited_hours=0)
    service = AnalysisService(settings=get_settings())
    async with session_factory() as session:
        await service.resume_run(
            session, org_a.id, run_id, action="hold", conviction=0.5, auto_approved=True
        )
        await session.commit()

    run = await _run(session_factory, org_a.id, run_id)
    assert run.config["approval"]["kind"] == STUB_AUTO_APPROVED
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision = await DecisionRepository().get_by_run_id(session, run_id, org_id=org_a.id)
    assert decision is not None
    assert decision.finalization_source == STUB_AUTO_APPROVED
    assert decision.dissent_summary.startswith(STUB_AUTO_APPROVED_DISSENT)


async def _decision_with_outcome(
    factory: Factory, org_id: UUID, *, source: str | None, correct: bool
) -> None:
    async with factory() as session:
        await set_org_context(session, org_id)
        run = await AnalysisRunRepository().create(
            session, org_id=org_id, ticker_symbol="MSFT", config={}
        )
        repo = DecisionRepository()
        decision = await repo.create(
            session,
            org_id=org_id,
            analysis_run_id=run.id,
            ticker="MSFT",
            action="buy",
            conviction=0.6,
            thesis_summary="t",
        )
        await repo.set_forecast(
            session,
            decision.id,
            p_outperform=0.6,
            flags=[],
            finalization_source=source,
            org_id=org_id,
        )
        await OutcomeRepository().create(
            session,
            org_id=org_id,
            decision_id=decision.id,
            horizon="1m",
            realized_return=0.05 if correct else -0.05,
            benchmark_return=0.0,
            was_correct=correct,
            returns_source="price_series",
        )
        await session.commit()


@pytest.mark.asyncio
async def test_auto_approved_decisions_stay_out_of_calibration(
    session_factory: Factory, org_a: Organization
) -> None:
    await _decision_with_outcome(session_factory, org_a.id, source=None, correct=False)
    await _decision_with_outcome(
        session_factory, org_a.id, source=AUTOPILOT_AUTO_APPROVED, correct=True
    )
    await _decision_with_outcome(
        session_factory, org_a.id, source=AUTOPILOT_AUTO_APPROVED, correct=True
    )

    async with session_factory() as session:
        stats = await MemoryService().get_calibration_stats(session, org_a.id)
    assert stats["total_outcomes"] == 1
    assert stats["hit_rate"] == 0.0
    assert stats["rolling_30d_accuracy"] == 0.0
    assert stats["auto_approved"] == {
        "hit_rate": 1.0,
        "total_outcomes": 2,
        "scored_outcomes": 2,
        "correct_outcomes": 2,
    }
