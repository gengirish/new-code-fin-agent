"""Repositories filter by ``org_id`` themselves, not only through RLS.

Each test stores a row for org A, then reads it with the session's RLS context set to org
A (so the database would show the row) while passing org B to the repository. Only the
repository's own ``WHERE org_id = ...`` stands between the caller and org A's data, so
these hold for any role the tests connect as, including one that bypasses RLS.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from quorum.domain.models import AuditLog, Claim, Organization
from quorum.infra.db import set_org_context
from quorum.repositories.agent_step import AgentStepRepository
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.api_key import ApiKeyRepository
from quorum.repositories.audit_log import AuditLogRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.watchlist import WatchlistRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _run_in(session_factory, org: Organization):
    async with session_factory() as session:
        await set_org_context(session, org.id)
        run = await AnalysisRunRepository().create(
            session, org_id=org.id, ticker_symbol="AAPL", config={}
        )
        await session.commit()
        return run.id


async def test_run_lookups_and_updates_ignore_another_orgs_run(
    session_factory, org_a: Organization, org_b: Organization
) -> None:
    run_id = await _run_in(session_factory, org_a)
    repo = AnalysisRunRepository()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        assert await repo.get_by_id(session, run_id, org_id=org_b.id) is None
        assert await repo.update_status(session, run_id, org_id=org_b.id, status="failed") is None
        assert not await repo.claim_status(
            session, run_id, org_id=org_b.id, from_status="pending", to_status="running"
        )
        assert await repo.merge_config(session, run_id, {"x": 1}, org_id=org_b.id) is None
        assert await repo.reset_for_retry(session, run_id, org_id=org_b.id) is None
        assert (
            await repo.set_data_quality(session, run_id, org_id=org_b.id, data_quality={}, mode="x")
            is None
        )
        await session.commit()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = await repo.get_by_id(session, run_id, org_id=org_a.id)
    assert run is not None
    assert (run.status, run.config, run.mode) == ("pending", {}, "live")


async def test_run_children_are_not_listed_for_another_org(
    session_factory, org_a: Organization, org_b: Organization
) -> None:
    run_id = await _run_in(session_factory, org_a)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await AgentStepRepository().append_step(
            session,
            org_id=org_a.id,
            analysis_run_id=run_id,
            agent_name="bull",
            step_order=1,
            output={"bull_thesis": "up"},
        )
        await DebateRepository().append_transcript(
            session,
            org_id=org_a.id,
            analysis_run_id=run_id,
            debate_type="investment",
            round=1,
            speaker="bull",
            content="up",
        )
        claim = Claim(
            org_id=org_a.id,
            analysis_run_id=run_id,
            agent="bull",
            text="Margins expand",
            stance="bull",
            confidence=0.7,
        )
        await ClaimRepository().create_batch(session, [claim])
        await DecisionRepository().create(
            session,
            org_id=org_a.id,
            analysis_run_id=run_id,
            ticker="AAPL",
            action="hold",
            conviction=0.5,
            thesis_summary="t",
        )
        await session.commit()

        claims = ClaimRepository()
        steps = AgentStepRepository()
        b = org_b.id
        assert await steps.list_by_run(session, run_id, org_id=b) == []
        assert await steps.latest_outputs(session, run_id, ("bull",), org_id=b) == {}
        assert await DebateRepository().list_by_run(session, run_id, org_id=b) == []
        assert await claims.list_by_run(session, run_id, org_id=b) == []
        assert await claims.existing_keys(session, run_id, org_id=b) == set()
        assert await claims.evidence_ids_by_claim(session, [claim.id], org_id=b) == {claim.id: []}
        assert await DecisionRepository().get_by_run_id(session, run_id, org_id=b) is None

        # The owning org still sees everything.
        assert len(await claims.list_by_run(session, run_id, org_id=org_a.id)) == 1
        assert await DecisionRepository().get_by_run_id(session, run_id, org_id=org_a.id)


async def test_watchlists_cannot_be_read_or_deleted_by_another_org(
    session_factory, org_a: Organization, org_b: Organization
) -> None:
    repo = WatchlistRepository()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        wl = await repo.create(session, org_id=org_a.id, name="Core")
        item = await repo.add_item(
            session, org_id=org_a.id, watchlist_id=wl.id, ticker_symbol="MSFT"
        )
        await session.commit()

        b = org_b.id
        assert await repo.get_by_id(session, wl.id, org_id=b) is None
        assert await repo.get_item_by_id(session, item.id, org_id=b) is None
        assert await repo.list_items_by_watchlist(session, wl.id, org_id=b) == []
        assert not await repo.remove_item(session, org_id=b, watchlist_id=wl.id, item_id=item.id)
        assert not await repo.delete(session, wl.id, org_id=b)
        await session.commit()

        assert await repo.get_by_id(session, wl.id, org_id=org_a.id) is not None
        assert len(await repo.list_items_by_watchlist(session, wl.id, org_id=org_a.id)) == 1


async def test_api_key_last_used_and_audit_trail_stay_in_their_org(
    session_factory, org_a: Organization, org_b: Organization
) -> None:
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        key = await ApiKeyRepository().create(
            session,
            org_id=org_a.id,
            name="k",
            key_hash=uuid4().hex,
            key_prefix="qk_test",
            scopes=["read"],
        )
        resource_id = uuid4()
        await AuditLogRepository().append(
            session,
            AuditLog(
                org_id=org_a.id, action="x.created", resource_type="x", resource_id=resource_id
            ),
        )
        await session.commit()

        await ApiKeyRepository().touch_last_used(
            session, org_id=org_b.id, key_id=key.id, at=datetime.now(UTC)
        )
        await session.commit()
        await session.refresh(key)
        assert key.last_used_at is None

        audit = AuditLogRepository()
        assert await audit.list_for_resource(session, resource_id, org_id=org_b.id) == []
        assert len(await audit.list_for_resource(session, resource_id, org_id=org_a.id)) == 1
