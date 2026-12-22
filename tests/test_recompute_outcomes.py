"""scripts/recompute_outcomes.py and OutcomeRecomputeService (QA defect D1)."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

NAN = float("nan")
REPO = Path(__file__).resolve().parents[1]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_recompute_rescores_nan_benchmark_outcome(session_factory: Any, org_a: Any) -> None:
    from quorum.domain.models import (
        AnalysisRun,
        AuditLog,
        Decision,
        Outcome,
        PriceSeries,
        Ticker,
    )
    from quorum.domain.outcome_scoring import OutcomeResult, UnscoredReason
    from quorum.infra.db import set_org_context
    from quorum.services.outcome_recompute_service import OutcomeRecomputeService
    from sqlalchemy import select

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="MSFT", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="MSFT",
            action="buy",
            conviction=0.7,
            thesis_summary="t",
            decided_at=datetime(2026, 11, 2, 4, 0, tzinfo=UTC),
        )
        session.add(decision)
        msft = Ticker(org_id=org_a.id, symbol="MSFT")
        spy = Ticker(org_id=org_a.id, symbol="SPY")
        session.add_all([msft, spy])
        await session.flush()
        bars = [
            (msft, date(2026, 11, 2), 400.0),
            (msft, date(2026, 11, 9), 440.0),  # +10%
            (spy, date(2026, 11, 2), 500.0),
            (spy, date(2026, 11, 6), 510.0),  # +2% — last real SPY bar
            (spy, date(2026, 11, 9), NAN),  # the bar that poisoned production
        ]
        session.add_all(
            PriceSeries(org_id=org_a.id, ticker_id=t.id, date=d, close=c) for t, d, c in bars
        )
        stored = Outcome(
            org_id=org_a.id,
            decision_id=decision.id,
            horizon="1w",
            realized_return=0.10,
            benchmark_return=NAN,
            benchmark_symbol="SPY",
            returns_source="price_series",
            was_correct=False,
            measured_at=datetime(2026, 11, 10, tzinfo=UTC),
        )
        session.add(stored)
        await session.commit()
        outcome_id, decision_id = stored.id, decision.id

    service = OutcomeRecomputeService()
    async with session_factory() as session:
        [plan] = await service.plan(session, org_a.id)
        assert (plan.old_result, plan.old_reason) == (
            OutcomeResult.UNSCORED,
            UnscoredReason.NO_BENCHMARK_DATA,
        )
        assert plan.new.benchmark_return == pytest.approx(0.02)
        assert plan.new.realized_return == pytest.approx(0.10)
        assert plan.new_result is OutcomeResult.CORRECT
        assert plan.changed and plan.result_changed
        await session.rollback()

    # Planning wrote nothing.
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = await session.get(Outcome, outcome_id)
        assert row is not None and row.was_correct is False
        assert row.benchmark_return != row.benchmark_return  # still NaN

    async with session_factory() as session:
        plans = await service.plan(session, org_a.id)
        assert await service.apply(session, org_a.id, plans) == 1
        await session.commit()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = await session.get(Outcome, outcome_id)
        assert row is not None
        assert row.benchmark_return == pytest.approx(0.02)
        assert row.was_correct is True
        audit = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.org_id == org_a.id,
                    AuditLog.action == "outcomes_recomputed",
                    AuditLog.resource_id == decision_id,
                )
            )
        ).scalar_one()
        [entry] = audit.metadata_["outcomes"]
        assert entry["old"]["benchmark_return"] is None
        assert entry["old"]["result"] == "unscored"
        assert entry["new"]["result"] == "correct"

    # A second plan is a no-op.
    async with session_factory() as session:
        assert not any(p.changed for p in await service.plan(session, org_a.id))
        await session.rollback()


def test_cli_refuses_remote_database_without_flag() -> None:
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO),
        "DATABASE_URL": "postgresql+asyncpg://u:p@ep-example.neon.tech/db",
    }
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "recompute_outcomes.py"), "--apply"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2
    assert "Refusing non-local database host" in result.stderr
