"""D1: the journal API reports non-finite and stub outcomes as UNSCORED."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_decision_detail_marks_nan_and_stub_outcomes_unscored(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role
    from quorum.domain.models import AnalysisRun, Decision, Outcome
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

    now = datetime.now(UTC)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="TATASTEEL", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="TATASTEEL",
            action="buy",
            conviction=0.68,
            thesis_summary="t",
            decided_at=now - timedelta(days=100),
        )
        session.add(decision)
        await session.flush()
        rows = {
            "1w": (0.10, float("nan"), "price_series", False),
            "1m": (0.08, 0.02, "price_series", True),
            "3m": (0.05, 0.01, "stub", True),
        }
        for horizon, (realized, benchmark, source, ok) in rows.items():
            session.add(
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon=horizon,
                    realized_return=realized,
                    benchmark_return=benchmark,
                    benchmark_symbol="SPY",
                    returns_source=source,
                    was_correct=ok,
                    measured_at=now,
                )
            )
        await session.commit()
        decision_id = decision.id

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    response = await async_client.get(f"/api/v1/journal/decisions/{decision_id}", headers=headers)
    assert response.status_code == 200
    assert "NaN" not in response.text
    ordered = json.loads(response.text)["outcomes"]
    assert [o["horizon"] for o in ordered] == ["1w", "1m", "3m"]  # D13
    outcomes = {o["horizon"]: o for o in ordered}

    assert outcomes["1w"]["result"] == "unscored"
    assert outcomes["1w"]["unscored_reason"] == "no_benchmark_data"
    assert outcomes["1w"]["benchmark_return"] is None
    assert outcomes["1w"]["realized_return"] == pytest.approx(0.10)
    assert outcomes["1m"]["result"] == "correct"
    assert outcomes["1m"]["unscored_reason"] is None
    assert outcomes["3m"]["result"] == "unscored"
    assert outcomes["3m"]["unscored_reason"] == "stub_data"


@pytest.mark.asyncio
async def test_calibration_by_horizon_in_duration_order(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    """D13: by_horizon keys arrive 1w, 1m, 3m whatever order Postgres groups them."""
    from quorum.domain.enums import Role
    from quorum.domain.models import AnalysisRun, Decision, Outcome
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

    now = datetime.now(UTC)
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
            decided_at=now - timedelta(days=100),
        )
        session.add(decision)
        await session.flush()
        for horizon in ("3m", "1m", "1w"):
            session.add(
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon=horizon,
                    realized_return=0.05,
                    benchmark_return=0.01,
                    returns_source="price_series",
                    was_correct=True,
                    measured_at=now,
                )
            )
        await session.commit()

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    body = (await async_client.get("/api/v1/journal/calibration", headers=headers)).json()
    assert list(body["by_horizon"]) == ["1w", "1m", "3m"]
