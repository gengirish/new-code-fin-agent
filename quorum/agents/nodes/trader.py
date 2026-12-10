"""Trader node — synthesizes debate into a transaction proposal."""

from __future__ import annotations

from typing import Any

from quorum.agents.llm_gateway import build_messages, gateway_for_node
from quorum.agents.schemas import TraderNodeOutput
from quorum.agents.state import AgentState, DecisionDraft, merge_cost, record_route


def trader_node(state: AgentState) -> dict[str, Any]:
    ticker = state.get("ticker") or "UNKNOWN"
    bull = state.get("bull_thesis") or "(none)"
    bear = state.get("bear_thesis") or "(none)"
    claims = state.get("claims") or []
    claims_text = "\n".join(f"- [{c.agent}] {c.text}" for c in claims[:12])

    gateway = gateway_for_node("trader")
    user = (
        f"Ticker: {ticker}\n"
        f"Bull thesis: {bull}\n"
        f"Bear thesis: {bear}\n"
        f"Claims:\n{claims_text or '(none)'}\n\n"
        "Propose a concrete buy/hold/sell action with reasoning and confidence."
    )
    output = gateway.structured(
        TraderNodeOutput,
        build_messages("Trader — structured transaction proposal only.", user),
        context={"ticker": ticker, "agent": "trader"},
    )
    draft = DecisionDraft(
        action=output.action.value,
        reasoning=output.reasoning,
        confidence=output.confidence,
        entry_price=output.entry_price,
        stop_loss=output.stop_loss,
        position_sizing=output.position_sizing,
        stub=gateway.is_stub,
    )
    return {
        "draft_decision": draft,
        "current_agent": "trader",
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, "trader"),
    }
