"""Unit tests for HITL interrupt detection and resume validation."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from quorum.agents.nodes.portfolio_manager import portfolio_manager_node
from quorum.agents.state import ClaimOutput, FinalDecision
from quorum.domain.models import AnalysisRun
from quorum.services.analysis_hitl import (
    HumanResumeInput,
    build_human_feedback,
    build_human_final_decision,
    review_provenance,
    summarize_interrupt_state,
)
from quorum.services.analysis_service import AnalysisService

pytestmark = pytest.mark.unit


def test_human_resume_input_rejects_invalid_action() -> None:
    with pytest.raises(ValueError, match="action must be one of"):
        HumanResumeInput(action="moon", conviction=0.5)


def test_human_resume_input_normalizes_action() -> None:
    resume = HumanResumeInput(action="BUY", conviction=0.8)
    assert resume.action == "buy"


def test_build_human_final_decision_uses_override() -> None:
    resume = HumanResumeInput(
        action="hold",
        conviction=0.6,
        thesis_override="Custom thesis",
        notes="Approved after risk review",
    )
    state = {"bull_thesis": "bull", "bear_thesis": "bear", "stub_mode": True}
    decision = build_human_final_decision(resume, state)
    assert decision.rating == "hold"
    assert decision.conviction == 0.6
    assert decision.investment_thesis == "Custom thesis"
    assert "Reviewer submitted HOLD (60%)" in decision.dissent_summary
    assert "Analyst notes: Approved after risk review" in decision.dissent_summary
    assert decision.stub is True


_REVIEW_STATE = {
    "bull_thesis": "Bull: analysts upgrading.",
    "bear_thesis": "Bear: EU fine overhang.",
    "risk_assessment": "Risk: macro and tariff sensitivity.",
    "draft_decision": {"action": "hold", "confidence": 0.62, "reasoning": "Balanced."},
}


def test_override_of_draft_is_recorded_as_a_change_not_an_approval() -> None:
    # Run 43d70a4d (2026-12-10): agents drafted HOLD 0.62, reviewer submitted SELL 0.62.
    resume = HumanResumeInput(action="sell", conviction=0.62, notes="I am approving")
    provenance = review_provenance(resume, _REVIEW_STATE)
    assert provenance == {
        "draft_action": "hold",
        "draft_conviction": 0.62,
        "changed_action": True,
        "changed_conviction": False,
    }
    decision = build_human_final_decision(resume, _REVIEW_STATE)
    assert decision.dissent_summary.startswith("Reviewer changed the agents' HOLD (62%) to SELL")
    assert "Analyst notes: I am approving" in decision.dissent_summary


def test_thesis_argues_for_the_submitted_action_and_dissent_keeps_the_other_side() -> None:
    sell = build_human_final_decision(
        HumanResumeInput(action="sell", conviction=0.6), _REVIEW_STATE
    )
    assert sell.investment_thesis == "Bear: EU fine overhang."
    assert "Opposing case: Bull: analysts upgrading." in sell.dissent_summary

    buy = build_human_final_decision(HumanResumeInput(action="buy", conviction=0.6), _REVIEW_STATE)
    assert buy.investment_thesis == "Bull: analysts upgrading."
    assert "Opposing case: Bear: EU fine overhang." in buy.dissent_summary

    hold = build_human_final_decision(
        HumanResumeInput(action="hold", conviction=0.62), _REVIEW_STATE
    )
    assert "Bull: analysts upgrading." in hold.investment_thesis
    assert "Bear: EU fine overhang." in hold.investment_thesis
    assert hold.dissent_summary.startswith("Reviewer approved the agents' HOLD (62%).")
    assert "Opposing case: Risk: macro and tariff sensitivity." in hold.dissent_summary


def test_conviction_change_alone_counts_as_an_override() -> None:
    resume = HumanResumeInput(action="hold", conviction=0.8)
    provenance = review_provenance(resume, _REVIEW_STATE)
    assert provenance["changed_action"] is False
    assert provenance["changed_conviction"] is True
    decision = build_human_final_decision(resume, _REVIEW_STATE)
    assert "changed the agents' HOLD (62%) to HOLD (80%)" in decision.dissent_summary


def test_summarize_interrupt_state_includes_claim_preview() -> None:
    claim = ClaimOutput(
        text="Revenue growth intact",
        stance="bullish",
        confidence=0.7,
        evidence_ids=["ev-1"],
        agent="bull_researcher",
    )
    summary = summarize_interrupt_state(
        run_id="run-1",
        run_status="awaiting_review",
        pending_nodes=["portfolio_manager"],
        state_values={
            "ticker": "AAPL",
            "trade_date": "2026-07-06",
            "claims": [claim],
            "risk_assessment": "Moderate tail risk",
        },
    )
    assert summary.pending_nodes == ["portfolio_manager"]
    assert summary.claim_count == 1
    assert summary.claims_preview[0]["agent"] == "bull_researcher"
    assert summary.risk_assessment == "Moderate tail risk"


@pytest.mark.asyncio
async def test_stream_graph_marks_interrupt_when_next_pending() -> None:
    service = AnalysisService()
    org_id = uuid4()
    run_id = uuid4()

    mock_graph = MagicMock()

    async def fake_astream(*_args: Any, **_kwargs: Any):
        yield {"trader": {"current_agent": "trader"}}

    mock_graph.astream = fake_astream
    snapshot = MagicMock()
    snapshot.next = ("portfolio_manager",)
    snapshot.values = {"ticker": "MSFT", "current_agent": "trader"}
    mock_graph.aget_state = AsyncMock(return_value=snapshot)

    session = AsyncMock()
    service._persistence.persist_node_update = AsyncMock()

    result = await service._stream_graph(
        session=session,
        graph=mock_graph,
        graph_config={"configurable": {"thread_id": str(run_id)}},
        org_id=org_id,
        run_id=run_id,
        initial_state={"ticker": "MSFT"},
        redis_client=None,
        step_order=0,
        stop_at_interrupt=True,
    )

    assert result["_interrupted"] is True
    assert result["_pending_nodes"] == ["portfolio_manager"]


@pytest.mark.asyncio
async def test_stream_graph_skips_interrupt_tuple_chunk() -> None:
    service = AnalysisService()
    org_id = uuid4()
    run_id = uuid4()

    mock_graph = MagicMock()

    async def fake_astream(*_args: Any, **_kwargs: Any):
        yield {"risk_neutral": {"current_agent": "risk_neutral"}}
        yield {"__interrupt__": (object(),)}

    mock_graph.astream = fake_astream
    snapshot = MagicMock()
    snapshot.next = ("portfolio_manager",)
    snapshot.values = {"ticker": "MSFT", "current_agent": "risk_neutral"}
    mock_graph.aget_state = AsyncMock(return_value=snapshot)

    session = AsyncMock()
    service._persistence.persist_node_update = AsyncMock()

    result = await service._stream_graph(
        session=session,
        graph=mock_graph,
        graph_config={"configurable": {"thread_id": str(run_id)}},
        org_id=org_id,
        run_id=run_id,
        initial_state={"ticker": "MSFT"},
        redis_client=None,
        step_order=0,
        stop_at_interrupt=True,
    )

    service._persistence.persist_node_update.assert_awaited_once()
    assert result["_interrupted"] is True
    assert result["_pending_nodes"] == ["portfolio_manager"]


@pytest.mark.asyncio
async def test_resume_run_rejects_non_awaiting_status() -> None:
    service = AnalysisService()
    org_id = uuid4()
    run_id = uuid4()
    run = AnalysisRun(
        id=run_id,
        org_id=org_id,
        ticker_symbol="AAPL",
        status="running",
        mode="stub",
        prompt_version="v1",
        config={},
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    session = AsyncMock()

    with pytest.raises(ValueError, match="not awaiting review"):
        await service.resume_run(
            session,
            org_id,
            run_id,
            action="buy",
            conviction=0.75,
        )


@pytest.mark.asyncio
async def test_resume_run_injects_human_override_and_finalizes() -> None:
    service = AnalysisService()
    org_id = uuid4()
    run_id = uuid4()
    run = AnalysisRun(
        id=run_id,
        org_id=org_id,
        ticker_symbol="AAPL",
        status="awaiting_review",
        mode="stub",
        prompt_version="v1",
        config={},
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    service._run_repo.update_status = AsyncMock(return_value=run)

    mock_graph = MagicMock()
    pending_snapshot = MagicMock()
    pending_snapshot.next = ("portfolio_manager",)
    pending_snapshot.values = {
        "ticker": "AAPL",
        "bull_thesis": "Strong moat",
        "bear_thesis": "Valuation stretched",
        "stub_mode": True,
    }
    completed_snapshot = MagicMock()
    completed_snapshot.values = {
        "final_decision": FinalDecision(
            rating="buy",
            executive_summary="Human approved",
            investment_thesis="Human approved",
            conviction=0.9,
            stub=True,
        ),
        "stub_mode": True,
        "llm_cost_usd": 0.0,
    }
    mock_graph.aupdate_state = AsyncMock()
    mock_graph.ainvoke = AsyncMock(
        return_value={
            "final_decision": FinalDecision(
                rating="buy",
                executive_summary="Human approved",
                investment_thesis="Human approved",
                conviction=0.9,
                stub=True,
            ),
            "stub_mode": True,
        }
    )
    mock_graph.aget_state = AsyncMock(side_effect=[pending_snapshot, completed_snapshot])
    service._finalize_run = AsyncMock(return_value=run)
    service._get_redis = MagicMock(return_value=None)
    session = AsyncMock()

    with (
        patch("quorum.services.analysis_service.set_org_context", new=AsyncMock()),
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            new=AsyncMock(return_value=mock_graph),
        ),
    ):
        await service.resume_run(
            session,
            org_id,
            run_id,
            action="buy",
            conviction=0.9,
            thesis_override="Human approved",
            notes="PM sign-off",
        )

    mock_graph.aupdate_state.assert_awaited_once()
    update_call = mock_graph.aupdate_state.await_args
    assert update_call.kwargs["as_node"] == "portfolio_manager"
    injected = update_call.args[1]
    assert injected["human_feedback"] == build_human_feedback(
        HumanResumeInput(
            action="buy",
            conviction=0.9,
            thesis_override="Human approved",
            notes="PM sign-off",
        )
    )
    assert isinstance(injected["final_decision"], FinalDecision)
    mock_graph.ainvoke.assert_awaited_once()
    service._finalize_run.assert_awaited_once()
    service._run_repo.update_status.assert_awaited_once()


@pytest.mark.asyncio
async def test_maybe_auto_resume_stub_calls_resume_when_awaiting_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quorum.workers.tasks import _maybe_auto_resume_stub

    org_id = uuid4()
    run_id = uuid4()
    run = AnalysisRun(
        id=run_id,
        org_id=org_id,
        ticker_symbol="AAPL",
        status="awaiting_review",
        mode="stub",
        prompt_version="v1",
        config={},
    )

    service = AnalysisService()
    service.get_run = AsyncMock(return_value=run)
    service.get_interrupt_state = AsyncMock(
        return_value=MagicMock(
            draft_decision={"action": "buy", "confidence": 0.72},
        ),
    )
    service.resume_run = AsyncMock()
    session = AsyncMock()

    monkeypatch.setenv("QUORUM_LLM_STUB", "1")

    await _maybe_auto_resume_stub(session, service, org_id, run_id)

    service.resume_run.assert_awaited_once_with(
        session,
        org_id,
        run_id,
        action="buy",
        conviction=0.72,
        auto_approved=True,
    )


@pytest.mark.asyncio
async def test_maybe_auto_resume_stub_skips_when_not_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quorum.workers.tasks import _maybe_auto_resume_stub

    org_id = uuid4()
    run_id = uuid4()
    run = AnalysisRun(
        id=run_id,
        org_id=org_id,
        ticker_symbol="AAPL",
        status="awaiting_review",
        mode="live",
        prompt_version="v1",
        config={},
    )

    service = AnalysisService()
    service.get_run = AsyncMock(return_value=run)
    service.resume_run = AsyncMock()
    session = AsyncMock()

    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.setattr(
        "quorum.workers.tasks.stub_mode_enabled",
        lambda: False,
    )

    await _maybe_auto_resume_stub(session, service, org_id, run_id)

    service.resume_run.assert_not_awaited()


def test_portfolio_manager_skips_llm_when_hitl_override_present() -> None:
    decision = FinalDecision(
        rating="buy",
        executive_summary="Human approved",
        investment_thesis="Human approved",
        conviction=0.9,
        stub=True,
    )
    result = portfolio_manager_node(
        {
            "human_feedback": {"action": "buy", "conviction": 0.9},
            "final_decision": decision,
            "stub_mode": True,
        }
    )
    assert result["final_decision"] == decision
    assert result["current_agent"] == "portfolio_manager"
    assert result["stub_mode"] is True
