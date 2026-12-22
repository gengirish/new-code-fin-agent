"""QA D2/D3 integration: every claim keeps a real evidence ref and is stored once."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

pytestmark = pytest.mark.integration

RUNS = "/api/v1/analysis/runs"
INVENTED_IDS = ["ev-1", "10-K p.3 line 4"]


def _inventing(real: Any) -> Any:
    """Wrap the stub so every claim cites ids that aren't in the run's evidence set.

    This is what a live model did before prompts listed citable ids (62e3f4a):
    persistence dropped every such id and the claim showed 0 evidence refs.
    """

    def structured(schema: Any, context: dict[str, Any]) -> Any:
        out = real(schema, context)
        claims = getattr(out, "claims", None)
        if not claims:
            return out
        invented = [c.model_copy(update={"evidence_ids": list(INVENTED_IDS)}) for c in claims]
        return out.model_copy(update={"claims": invented})

    return structured


def _key(c: dict[str, Any]) -> tuple[str, str, str]:
    return (c["agent"], " ".join(c["text"].split()).lower(), c["stance"])


@pytest.mark.asyncio
async def test_invented_ids_still_leave_every_claim_cited_and_unique(
    async_client: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
    ingestion_stub_env: None,
    analysis_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quorum.agents import llm_gateway
    from quorum.domain.enums import Role
    from quorum.workers.tasks import ingest_ticker_task, run_analysis_task

    from tests.conftest import dev_auth_header

    monkeypatch.setattr(
        llm_gateway,
        "_deterministic_structured",
        _inventing(llm_gateway._deterministic_structured),
    )
    monkeypatch.setattr("quorum.api.v1.ingestion.enqueue_ingestion_job", AsyncMock())
    monkeypatch.setattr("quorum.api.v1.analysis.enqueue_analysis_job", AsyncMock())
    headers = dev_auth_header(org_a.id, Role.ANALYST, user_a.email, user_id=user_a_clerk_sub)
    sources = ["yahoo_finance", "sec_edgar", "news"]

    ingest = await async_client.post(
        "/api/v1/ingestion/runs", json={"ticker": "MSFT", "sources": sources}, headers=headers
    )
    await ingest_ticker_task({}, ingest.json()["run_id"], str(org_a.id), "MSFT", sources)
    created = await async_client.post(RUNS, json={"ticker": "MSFT"}, headers=headers)
    run_id = created.json()["run_id"]
    await run_analysis_task({}, run_id, str(org_a.id), "MSFT")

    claims = (await async_client.get(f"{RUNS}/{run_id}/claims", headers=headers)).json()
    assert len({c["agent"] for c in claims}) >= 9  # analysts, debate and risk all present
    # D2: every claim links >= 1 real evidence row despite the invented ids.
    no_refs = [c["text"][:40] for c in claims if not c["evidence_ids"]]
    assert no_refs == []
    # Every ref here came from the sanitizer, so every claim is labelled as a fallback.
    assert all(c["evidence_fallback"] for c in claims)
    # D3: debate and risk claims are no longer stored twice.
    keys = [_key(c) for c in claims]
    assert len(keys) == len(set(keys))
    debate_agents = {c["agent"] for c in claims} & {"bull_researcher", "bear_researcher"}
    assert debate_agents, "debate claims expected in the run"


@pytest.mark.asyncio
async def test_claims_endpoint_collapses_duplicate_rows_from_old_runs(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role
    from quorum.domain.models import AnalysisRun, Claim
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="MSFT", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        # Two copies per debate claim, as the pre-fix persistence wrote them.
        for text in ("Cloud growth re-accelerates", "Capex weighs on FCF"):
            for _ in range(2):
                session.add(
                    Claim(
                        org_id=org_a.id,
                        analysis_run_id=run.id,
                        agent="bull_researcher",
                        text=text,
                        stance="bullish",
                        confidence=0.7,
                    )
                )
        await session.commit()
        run_id = run.id

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    claims = (await async_client.get(f"{RUNS}/{run_id}/claims", headers=headers)).json()
    assert sorted(c["text"] for c in claims) == [
        "Capex weighs on FCF",
        "Cloud growth re-accelerates",
    ]
