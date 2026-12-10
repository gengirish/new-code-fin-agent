"""Debate nodes — bull/bear researchers and risk committee."""

from __future__ import annotations

from typing import Any

from quorum.agents.llm_gateway import build_messages, gateway_for_node, load_prompt_template
from quorum.agents.schemas import (
    BearDebateOutput,
    BullDebateOutput,
    ClaimDraft,
    RiskCommitteeOutput,
)
from quorum.agents.state import (
    CITE_ONLY_LISTED_IDS,
    AgentState,
    ClaimOutput,
    DebateRound,
    DecisionDraft,
    evidence_fallback_flags,
    evidence_snippet,
    merge_cost,
    record_route,
    sanitize_claim_evidence,
    state_evidence_ids,
)

_DEBATE_TEMPLATE = load_prompt_template("prompts/v1/debate.md")


def _drafts_to_claims(
    state: AgentState,
    drafts: list[ClaimDraft],
    agent: str,
    stub: bool,
    evidence_ids: list[str],
) -> list[ClaimOutput]:
    clean = sanitize_claim_evidence(state, drafts, evidence_ids, agent=agent)
    flags = evidence_fallback_flags(state, drafts, clean)
    return [
        ClaimOutput(
            text=d.text,
            stance=d.stance,
            confidence=d.confidence,
            evidence_ids=d.evidence_ids,
            agent=agent,
            stub=stub,
            evidence_fallback=fallback,
        )
        for d, fallback in zip(clean, flags, strict=True)
    ]


def _analyst_context(state: AgentState) -> str:
    parts = []
    for key, label in (
        ("fundamentals_summary", "Fundamentals"),
        ("sentiment_summary", "Sentiment"),
        ("news_summary", "News"),
        ("technical_summary", "Technical"),
    ):
        text = state.get(key) or ""
        if text:
            parts.append(f"{label}: {text[:400]}")
    return "\n".join(parts) if parts else "(no analyst summaries yet)"


def _debate_evidence_ids(state: AgentState) -> list[str]:
    ids = state_evidence_ids(state, "sec_edgar", "yahoo_finance", "news", "social")
    if ids:
        return ids
    return [
        str(item.id if hasattr(item, "id") else item.get("id"))
        for item in (state.get("evidence") or [])[:2]
    ]


def bull_researcher_node(state: AgentState) -> dict[str, Any]:
    ticker = state.get("ticker") or "UNKNOWN"
    trade_date = state.get("trade_date") or ""
    round_number = int(state.get("debate_rounds") or 0) + 1
    max_rounds = int(state.get("max_debate_rounds") or 2)
    evidence_ids = _debate_evidence_ids(state)

    gateway = gateway_for_node("bull_researcher")
    prompt = _DEBATE_TEMPLATE.format(
        role="Bull Researcher",
        ticker=ticker,
        trade_date=trade_date,
        round_number=round_number,
        max_rounds=max_rounds,
        bull_thesis=state.get("bull_thesis") or "(opening round)",
        bear_thesis=state.get("bear_thesis") or "(none yet)",
        analyst_context=_analyst_context(state),
        evidence=evidence_snippet(state, evidence_ids),
        output_field="thesis",
    )
    output = gateway.structured(
        BullDebateOutput,
        messages=build_messages(
            f"Bull researcher — structured output only. {CITE_ONLY_LISTED_IDS}", prompt
        ),
        context={"ticker": ticker, "agent": "bull_researcher", "evidence_ids": evidence_ids},
    )
    claims = _drafts_to_claims(
        state, output.claims, "bull_researcher", gateway.is_stub, evidence_ids
    )
    debate_entry = DebateRound(
        round_number=round_number,
        agent="bull_researcher",
        summary=output.thesis,
        claims=claims,
        stub=gateway.is_stub,
    )
    return {
        "bull_thesis": output.thesis,
        "claims": claims,
        "debate_transcripts": [debate_entry],
        "current_agent": "bull_researcher",
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, "bull_researcher"),
    }


def bear_researcher_node(state: AgentState) -> dict[str, Any]:
    ticker = state.get("ticker") or "UNKNOWN"
    trade_date = state.get("trade_date") or ""
    round_number = int(state.get("debate_rounds") or 0) + 1
    max_rounds = int(state.get("max_debate_rounds") or 2)
    evidence_ids = _debate_evidence_ids(state)

    gateway = gateway_for_node("bear_researcher")
    prompt = _DEBATE_TEMPLATE.format(
        role="Bear Researcher",
        ticker=ticker,
        trade_date=trade_date,
        round_number=round_number,
        max_rounds=max_rounds,
        bull_thesis=state.get("bull_thesis") or "(none)",
        bear_thesis=state.get("bear_thesis") or "(opening round)",
        analyst_context=_analyst_context(state),
        evidence=evidence_snippet(state, evidence_ids),
        output_field="thesis",
    )
    output = gateway.structured(
        BearDebateOutput,
        messages=build_messages(
            f"Bear researcher — structured output only. {CITE_ONLY_LISTED_IDS}", prompt
        ),
        context={"ticker": ticker, "agent": "bear_researcher", "evidence_ids": evidence_ids},
    )
    claims = _drafts_to_claims(
        state, output.claims, "bear_researcher", gateway.is_stub, evidence_ids
    )
    debate_entry = DebateRound(
        round_number=round_number,
        agent="bear_researcher",
        summary=output.thesis,
        claims=claims,
        stub=gateway.is_stub,
    )
    return {
        "bear_thesis": output.thesis,
        "debate_rounds": round_number,
        "claims": claims,
        "debate_transcripts": [debate_entry],
        "current_agent": "bear_researcher",
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, "bear_researcher"),
    }


def _run_risk_node(state: AgentState, node_name: str, risk_agent: str) -> dict[str, Any]:
    ticker = state.get("ticker") or "UNKNOWN"
    draft = state.get("draft_decision")
    draft_text = ""
    if isinstance(draft, DecisionDraft):
        draft_text = f"{draft.action}: {draft.reasoning}"
    elif isinstance(draft, dict):
        draft_text = f"{draft.get('action')}: {draft.get('reasoning')}"

    evidence_ids = _debate_evidence_ids(state)
    gateway = gateway_for_node(node_name)
    prompt = _DEBATE_TEMPLATE.format(
        role=f"Risk Analyst ({risk_agent})",
        ticker=ticker,
        trade_date=state.get("trade_date") or "",
        round_number=int(state.get("risk_rounds") or 0) + 1,
        max_rounds=int(state.get("max_risk_rounds") or 1),
        bull_thesis=state.get("bull_thesis") or "",
        bear_thesis=state.get("bear_thesis") or "",
        analyst_context=f"Trader proposal: {draft_text}\n{_analyst_context(state)}",
        evidence=evidence_snippet(state, evidence_ids),
        output_field="assessment",
    )
    output = gateway.structured(
        RiskCommitteeOutput,
        messages=build_messages(
            f"Risk committee ({risk_agent}) — structured output only. {CITE_ONLY_LISTED_IDS}",
            prompt,
        ),
        context={
            "ticker": ticker,
            "agent": node_name,
            "risk_agent": risk_agent,
            "evidence_ids": evidence_ids,
        },
    )
    claims = _drafts_to_claims(state, output.claims, node_name, gateway.is_stub, evidence_ids)
    debate_entry = DebateRound(
        round_number=int(state.get("risk_rounds") or 0) + 1,
        agent=node_name,
        summary=output.assessment,
        claims=claims,
        stub=gateway.is_stub,
    )
    return {
        "risk_assessment": output.assessment,
        "claims": claims,
        "debate_transcripts": [debate_entry],
        "current_agent": node_name,
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, node_name),
    }


def risk_aggressive_node(state: AgentState) -> dict[str, Any]:
    return _run_risk_node(state, "risk_aggressive", "aggressive")


def risk_conservative_node(state: AgentState) -> dict[str, Any]:
    return _run_risk_node(state, "risk_conservative", "conservative")


def risk_neutral_node(state: AgentState) -> dict[str, Any]:
    result = _run_risk_node(state, "risk_neutral", "neutral")
    result["risk_rounds"] = int(state.get("risk_rounds") or 0) + 1
    result["current_agent"] = "risk_neutral"
    return result
