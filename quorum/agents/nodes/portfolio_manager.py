"""Portfolio manager node — final rated decision."""

from __future__ import annotations

import logging
from typing import Any

from quorum.agents.llm_gateway import build_messages, gateway_for_node, load_prompt_template
from quorum.agents.schemas import PortfolioManagerOutput
from quorum.agents.state import (
    AgentState,
    DecisionDraft,
    FinalDecision,
    merge_cost,
    record_route,
)
from quorum.config import get_settings
from quorum.domain.benchmarks import benchmark_for
from quorum.domain.contradictions import adjust_conviction_for_trust
from quorum.domain.rating import (
    FLAG_STUB,
    RATINGS_5_TIER,
    normalize_p_outperform,
    parse_rating,
    rating_to_action,
)

logger = logging.getLogger(__name__)

_PM_TEMPLATE = load_prompt_template("prompts/v1/pm.md")

_VALID_RATINGS = {r.lower() for r in RATINGS_5_TIER}


def _resolve_final_rating(output: PortfolioManagerOutput) -> str:
    """Return a validated lowercase 5-tier rating for the final decision.

    The structured schema normally yields a clean :class:`PortfolioRating` enum,
    but a weak/malformed provider response can leave it missing or off-scale.
    When that happens we recover a rating from the prose via ``parse_rating`` so
    the node never emits an unparseable action string downstream.
    """
    raw = getattr(output.rating, "value", output.rating)
    candidate = str(raw).strip().lower()
    if candidate in _VALID_RATINGS:
        return candidate
    prose = f"{output.executive_summary}\n{output.investment_thesis}"
    return parse_rating(prose).lower()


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


def _format_contradictions(contradictions: list[dict[str, Any]] | None) -> str:
    if not contradictions:
        return "(none detected)"
    lines: list[str] = []
    for row in contradictions[:6]:
        lines.append(
            f"- [{row.get('severity', 'low')}] {row.get('topic')}: "
            f"{str(row.get('side_a', ''))[:120]} vs {str(row.get('side_b', ''))[:120]}"
        )
    return "\n".join(lines)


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
    confidence_band = str(state.get("confidence_band") or "medium")
    aggregate_credibility = state.get("aggregate_credibility")
    contradictions = state.get("contradictions") or []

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
    scored_evidence = state.get("source_credibility") or []
    credibility_summary = (
        "\n".join(
            f"- {row.get('source_type')} ({row.get('label', 'n/a')}): "
            f"{row.get('credibility', 0):.2f}"
            for row in scored_evidence[:8]
        )
        or "(not scored)"
    )

    gateway = gateway_for_node("portfolio_manager")
    prompt = _PM_TEMPLATE.format(
        ticker=ticker,
        benchmark_symbol=benchmark_for(ticker, default=get_settings().DEFAULT_BENCHMARK),
        trade_date=trade_date,
        trader_proposal=trader_proposal,
        risk_assessment=state.get("risk_assessment") or "(none)",
        lessons=lessons,
        claims_summary=claims_summary or "(none)",
        confidence_band=confidence_band,
        aggregate_credibility=(
            f"{float(aggregate_credibility):.2f}"
            if aggregate_credibility is not None
            else "unknown"
        ),
        contradictions_summary=_format_contradictions(contradictions),
        credibility_summary=credibility_summary,
    )
    output = gateway.structured(
        PortfolioManagerOutput,
        build_messages(
            "Portfolio Manager — final structured decision only. When referencing evidence, "
            "cite only evidence ids that appear in the key claims; never invent ids.",
            prompt,
        ),
        context={"ticker": ticker, "agent": "portfolio_manager"},
    )
    adjusted_conviction = adjust_conviction_for_trust(
        output.conviction,
        confidence_band=confidence_band,
        contradictions=contradictions,
    )
    rating = _resolve_final_rating(output)
    action = rating_to_action(rating)
    logger.info(
        "portfolio_manager decision ticker=%s rating=%s action=%s conviction=%.2f",
        ticker,
        rating,
        action,
        adjusted_conviction,
    )
    p_outperform, p_flags = normalize_p_outperform(output.p_outperform, rating)
    if gateway.is_stub:
        p_flags = [*p_flags, FLAG_STUB]
    final = FinalDecision(
        rating=rating,
        executive_summary=output.executive_summary,
        investment_thesis=output.investment_thesis,
        conviction=adjusted_conviction,
        dissent_summary=output.dissent_summary,
        price_target=output.price_target,
        time_horizon=output.time_horizon,
        p_outperform=p_outperform,
        p_outperform_flags=p_flags,
        stub=gateway.is_stub,
    )
    return {
        "final_decision": final,
        "current_agent": "portfolio_manager",
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, "portfolio_manager"),
    }
