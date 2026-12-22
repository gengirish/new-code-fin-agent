"""QA D4 integration: the journal serves full bull and bear cases for old decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_decision_detail_serves_full_debate_for_a_truncated_decision(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role
    from quorum.domain.models import AgentStep, AnalysisRun, Decision
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

    bull_r1, bull = "Opening bull.", " ".join(["creates a favorable setup"] * 40)
    bear = " ".join(["valuation unjustified by disclosed margins"] * 40)
    old_thesis = f"Bull case: {bull[:400]}\n\nBear case: {bear[:400]}"[:500]
    now = datetime.now(UTC)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="TATASTEEL", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        steps = [
            ("bull_researcher", {"bull_thesis": bull_r1}),
            ("bear_researcher", {"bear_thesis": "Opening bear."}),
            ("bull_researcher", {"bull_thesis": bull}),
            ("bear_researcher", {"bear_thesis": bear}),
        ]
        for order, (agent, output) in enumerate(steps, start=6):
            session.add(
                AgentStep(
                    org_id=org_a.id,
                    analysis_run_id=run.id,
                    agent_name=agent,
                    step_order=order,
                    status="completed",
                    output=output,
                    started_at=now,
                    completed_at=now,
                )
            )
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="TATASTEEL",
            action="buy",
            conviction=0.68,
            thesis_summary=old_thesis,
            decided_at=now,
        )
        session.add(decision)
        await session.commit()
        decision_id = decision.id

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    body = (
        await async_client.get(f"/api/v1/journal/decisions/{decision_id}", headers=headers)
    ).json()
    assert body["bull_case"] == bull  # last round, in full
    assert body["bear_case"] == bear
    assert body["decision"]["thesis_summary"] == old_thesis  # stored row untouched

    listing = (await async_client.get("/api/v1/journal/decisions", headers=headers)).json()
    assert all(item["bull_case"] is None for item in listing["items"])
