"""Portfolio manager node — final rated decision."""

from __future__ import annotations

from typing import Any

from quorum.agents.llm_gateway import LLMGateway, build_messages, load_prompt_template
from quorum.agents.schemas import PortfolioManagerOutput
from quorum.agents.state import AgentState, DecisionDraft, FinalDecision, merge_cost

_PM_TEMPLATE = load_prompt_template("prompts/v1/pm.md")


def _hitl_final_decision(state: AgentState) -> FinalDecision | None:
    """Return analyst override when resume injected human_feedback + final_decision."""
    if state.get("human_feedback") is None:
        return None
    existing = state.get("final_decision")
    if existing is None:
        return None
    if isinstance(existing, FinalDecision):
        return existing
    return FinalDecision.model_validate(existing)


def portfolio_manager_node(state: AgentState) -> dict[str, Any]:
    hitl_decision = _hitl_final_decision(state)
    if hitl_decision is not None:
        return {
            "final_decision": hitl_decision,
            "current_agent": "portfolio_manager",
            "stub_mode": bool(state.get("stub_mode")),
        }

    ticker = state.get("ticker") or "UNKNOWN"
    trade_date = state.get("trade_date") or ""
    lessons = "; ".join(state.get("lessons_context") or []) or "(none)"

    draft = state.get("draft_decision")
    if isinstance(draft, DecisionDraft):
        trader_proposal = f"{draft.action} — {draft.reasoning}"
    elif isinstance(draft, dict):
        trader_proposal = f"{draft.get('action')} — {draft.get('reasoning')}"
    else:
        trader_proposal = "(no trader proposal)"

    claims = state.get("claims") or []
    claims_summary = "\n".join(
        f"- [{c.stance}] {c.text[:200]} (evidence: {', '.join(c.evidence_ids[:2])})"
        for c in claims[:15]
    )

    gateway = LLMGateway()
    prompt = _PM_TEMPLATE.format(
        ticker=ticker,
        trade_date=trade_date,
        trader_proposal=trader_proposal,
        risk_assessment=state.get("risk_assessment") or "(none)",
        lessons=lessons,
        claims_summary=claims_summary or "(none)",
    )
    output = gateway.structured(
        PortfolioManagerOutput,
        build_messages("Portfolio Manager — final structured decision only.", prompt),
        context={"ticker": ticker, "agent": "portfolio_manager"},
    )
    final = FinalDecision(
        rating=output.rating.value,
        executive_summary=output.executive_summary,
        investment_thesis=output.investment_thesis,
        conviction=output.conviction,
        dissent_summary=output.dissent_summary,
        price_target=output.price_target,
        time_horizon=output.time_horizon,
        stub=gateway.is_stub,
    )
    return {
        "final_decision": final,
        "current_agent": "portfolio_manager",
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
    }
