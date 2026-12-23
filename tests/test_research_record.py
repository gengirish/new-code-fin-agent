"""Per-run research record: hashing, route recording, HITL approver, and the export API."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from quorum.agents.state import merge_routes, record_route
from quorum.domain.enums import AuditAction, AuditResourceType, Role
from quorum.domain.models import (
    AnalysisRun,
    AuditLog,
    Claim,
    ClaimEvidence,
    DebateTranscript,
    Decision,
    Evidence,
    Organization,
    User,
)
from quorum.domain.research_record import (
    build_envelope,
    content_hash,
    mode_warning,
    verify_envelope,
)
from quorum.infra.db import set_org_context
from quorum.services.analysis_service import AnalysisService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header


def _record_path(run_id: UUID) -> str:
    return f"/api/v1/compliance/runs/{run_id}/research-record"


# --- unit ------------------------------------------------------------------------------


@pytest.mark.unit
def test_content_hash_ignores_key_order_and_serializes_ids_and_times() -> None:
    rid = uuid4()
    at = datetime(2026, 12, 1, 15, 30, tzinfo=UTC)
    a = {"run": {"id": rid, "started_at": at}, "claims": []}
    b = {"claims": [], "run": {"started_at": at.isoformat(), "id": str(rid)}}
    assert content_hash(a) == content_hash(b)


@pytest.mark.unit
def test_envelope_verifies_and_detects_tampering() -> None:
    envelope = build_envelope(
        {"claims": [{"text": "Margins expanding"}]},
        exported_at=datetime.now(UTC),
        exported_by=uuid4(),
    )
    assert verify_envelope(envelope)
    envelope["record"]["claims"][0]["text"] = "Margins collapsing"
    assert not verify_envelope(envelope)


@pytest.mark.unit
def test_export_metadata_is_outside_the_hash() -> None:
    record = {"claims": []}
    jan, jun = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC)
    first = build_envelope(record, exported_at=jan, exported_by=None)
    later = build_envelope(record, exported_at=jun, exported_by=uuid4())
    assert first["content_sha256"] == later["content_sha256"]


@pytest.mark.unit
def test_mode_warning_labels_non_live_runs() -> None:
    assert mode_warning("live") is None
    assert "STUB MODE" in (mode_warning("stub") or "")
    assert "DEGRADED" in (mode_warning("degraded") or "")


@pytest.mark.unit
def test_record_route_uses_pinned_route_or_stub() -> None:
    live = SimpleNamespace(is_stub=False, provider="anthropic", model="claude-haiku-4-5")
    stub = SimpleNamespace(is_stub=True, provider=None, model=None)
    assert record_route(live, "trader") == {"llm_routes": {"trader": "anthropic/claude-haiku-4-5"}}
    assert record_route(stub, "trader") == {"llm_routes": {"trader": "stub"}}
    merged = merge_routes({"trader": "a/x"}, {"portfolio_manager": "b/y"})
    assert merged == {"trader": "a/x", "portfolio_manager": "b/y"}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_resume_run_records_the_approver_before_resuming() -> None:
    org_id, run_id, user_id = uuid4(), uuid4(), uuid4()
    run = SimpleNamespace(org_id=org_id, status="awaiting_review", ticker_symbol="AAPL")
    run_repo = MagicMock()
    run_repo.get_by_id = AsyncMock(return_value=run)
    run_repo.update_status = AsyncMock()
    run_repo.merge_config = AsyncMock()
    audit = MagicMock()
    audit.record = AsyncMock()
    service = AnalysisService(run_repo=run_repo, audit_service=audit, redis_client=MagicMock())

    graph = MagicMock()
    paused = {"draft_decision": {"action": "hold", "confidence": 0.62, "reasoning": "Balanced."}}
    graph.aget_state = AsyncMock(
        return_value=SimpleNamespace(next=("portfolio_manager",), values=paused)
    )
    # Stop at the graph resume: everything before it must already be on record.
    graph.aupdate_state = AsyncMock(side_effect=RuntimeError("stop before resume"))
    session = AsyncMock()
    # One parent records the call order across the audit, session and graph mocks.
    parent = MagicMock()
    parent.attach_mock(audit.record, "audit.record")
    parent.attach_mock(session.commit, "session.commit")
    parent.attach_mock(graph.aupdate_state, "graph.aupdate_state")
    with (
        patch("quorum.services.analysis_service.set_org_context", AsyncMock()),
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=graph),
        ),
        pytest.raises(RuntimeError, match="stop before resume"),
    ):
        await service.resume_run(
            session,
            org_id,
            run_id,
            action="buy",
            conviction=0.7,
            notes="Checked the bear case",
            actor_user_id=user_id,
        )

    audit.record.assert_awaited_once()
    args, kwargs = audit.record.await_args
    assert args[2] == AuditAction.HITL_REVIEW_SUBMITTED
    assert kwargs["actor_user_id"] == user_id
    assert kwargs["resource_id"] == run_id
    meta = kwargs["metadata"]
    assert meta["action"] == "buy"
    assert meta["auto_approved"] is False
    # The agents' draft sits next to the submission, so an override reads as one.
    assert meta["draft_action"] == "hold"
    assert meta["draft_conviction"] == 0.62
    assert meta["changed_action"] is True
    run_repo.merge_config.assert_awaited_once()
    assert run_repo.merge_config.await_args.args[2]["review"]["changed_action"] is True
    # On record means committed: the audit row is written and committed before the resume.
    order = [name for name, *_ in parent.mock_calls]
    assert order.index("audit.record") < order.index("session.commit")
    assert order.index("session.commit") < order.index("graph.aupdate_state")


@pytest.mark.unit
async def test_resume_without_pending_interrupt_records_nothing() -> None:
    org_id, run_id = uuid4(), uuid4()
    run = SimpleNamespace(org_id=org_id, status="awaiting_review", ticker_symbol="AAPL")
    run_repo = MagicMock()
    run_repo.get_by_id = AsyncMock(return_value=run)
    run_repo.update_status = AsyncMock()
    audit = MagicMock()
    audit.record = AsyncMock()
    service = AnalysisService(run_repo=run_repo, audit_service=audit, redis_client=MagicMock())
    graph = MagicMock()
    run_repo.merge_config = AsyncMock()
    graph.aget_state = AsyncMock(return_value=SimpleNamespace(next=(), values={}))
    session = AsyncMock()
    with (
        patch("quorum.services.analysis_service.set_org_context", AsyncMock()),
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=graph),
        ),
        pytest.raises(ValueError, match="no pending graph interrupt"),
    ):
        await service.resume_run(session, org_id, run_id, action="buy", conviction=0.7)

    audit.record.assert_not_awaited()
    run_repo.update_status.assert_not_awaited()
    run_repo.merge_config.assert_not_awaited()
    session.commit.assert_not_awaited()


# --- integration -----------------------------------------------------------------------


async def _seed_completed_run(
    session_factory: async_sessionmaker[AsyncSession],
    org: Organization,
    reviewer: User | None,
    *,
    status: str = "completed",
) -> UUID:
    async with session_factory() as session:
        await set_org_context(session, org.id)
        run = AnalysisRun(
            org_id=org.id,
            ticker_symbol="AAPL",
            status=status,
            mode="live",
            prompt_version="v1",
            cost_usd=Decimal("0.123456"),
            conviction=0.62,
            config={"llm_routes": {"portfolio_manager": "anthropic/claude-sonnet-5"}},
            completed_at=datetime.now(UTC) if status == "completed" else None,
        )
        session.add(run)
        await session.flush()
        evidence = Evidence(
            org_id=org.id,
            analysis_run_id=run.id,
            source_type="sec_filing",
            source_ref="AAPL-10K-2026",
            span="Item 7, para 3",
            content="Services revenue grew 14% year over year.",
            metadata_={"url": "https://www.sec.gov/example-10k"},
        )
        claim = Claim(
            org_id=org.id,
            analysis_run_id=run.id,
            agent="fundamentals_analyst",
            text="Services growth offsets hardware softness.",
            stance="bullish",
            confidence=0.7,
        )
        session.add_all([evidence, claim])
        await session.flush()
        session.add(ClaimEvidence(claim_id=claim.id, evidence_id=evidence.id))
        session.add_all(
            [
                DebateTranscript(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    debate_type="investment",
                    round=1,
                    speaker="bull",
                    content="Services mix lifts margins.",
                ),
                DebateTranscript(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    debate_type="investment",
                    round=1,
                    speaker="bear",
                    content="China demand is a real risk.",
                ),
                Decision(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    ticker="AAPL",
                    action="buy",
                    conviction=0.62,
                    thesis_summary="Services-led margin expansion.",
                    dissent_summary="Bear: China demand risk unresolved.",
                    decided_at=datetime.now(UTC),
                ),
                AuditLog(
                    org_id=org.id,
                    actor_user_id=reviewer.id if reviewer else None,
                    action=AuditAction.HITL_REVIEW_SUBMITTED,
                    resource_type=AuditResourceType.ANALYSIS_RUN,
                    resource_id=run.id,
                    metadata_={"action": "buy", "conviction": 0.62, "auto_approved": False},
                ),
            ]
        )
        await session.commit()
        return run.id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_research_record_export_contents_hash_and_audit(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a,
) -> None:
    run_id = await _seed_completed_run(session_factory, org_a, user_a)
    headers = dev_auth_header(
        org_a.id, Role.ADMIN, f"admin-{uuid4().hex[:8]}@test.quorum", user_id=user_a_clerk_sub
    )

    first = await async_client.get(_record_path(run_id), headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    record = body["record"]

    assert verify_envelope(body)
    assert record["run"]["ticker"] == "AAPL"
    assert record["run"]["mode_warning"] is None
    assert record["run"]["cost_usd"] == pytest.approx(0.123456)
    assert record["run"]["llm_routes"] == {"portfolio_manager": "anthropic/claude-sonnet-5"}
    assert record["claims"][0]["evidence_ids"] == [record["evidence"][0]["id"]]
    assert record["evidence"][0]["source_url"] == "https://www.sec.gov/example-10k"
    assert {d["speaker"] for d in record["debate"]} == {"bull", "bear"}
    assert record["decision"]["dissent_summary"].startswith("Bear:")
    assert "shipped_to" not in record["decision"]
    assert record["human_review"][0]["reviewer_user_id"] == str(user_a.id)
    assert "not investment advice" in record["disclaimer"]

    second = await async_client.get(_record_path(run_id), headers=headers)
    assert second.json()["content_sha256"] == body["content_sha256"]

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.resource_id == run_id,
                        AuditLog.action == AuditAction.RESEARCH_RECORD_EXPORTED,
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(rows) == 2
    assert all(r.metadata_["content_sha256"] == body["content_sha256"] for r in rows)
    assert all(r.actor_user_id == user_a.id for r in rows)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_research_record_rejects_viewer_other_org_and_unfinished_runs(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    user_a: User,
) -> None:
    run_id = await _seed_completed_run(session_factory, org_a, user_a)
    running_id = await _seed_completed_run(session_factory, org_a, None, status="running")

    viewer = dev_auth_header(org_a.id, Role.VIEWER, f"viewer-{uuid4().hex[:8]}@test.quorum")
    assert (await async_client.get(_record_path(run_id), headers=viewer)).status_code == 403

    other_org = dev_auth_header(org_b.id, Role.ADMIN, f"admin-b-{uuid4().hex[:8]}@test.quorum")
    assert (await async_client.get(_record_path(run_id), headers=other_org)).status_code == 404

    analyst = dev_auth_header(org_a.id, Role.ANALYST, f"analyst-{uuid4().hex[:8]}@test.quorum")
    assert (await async_client.get(_record_path(running_id), headers=analyst)).status_code == 409
    assert (await async_client.get(_record_path(run_id), headers=analyst)).status_code == 200
