"""Analyst nodes — fundamentals, sentiment, news, technical."""

from __future__ import annotations

from typing import Any

from quorum.agents.llm_gateway import build_messages, gateway_for_node, load_prompt_template
from quorum.agents.schemas import AnalystNodeOutput, ClaimDraft
from quorum.agents.state import (
    CITE_ONLY_LISTED_IDS,
    AgentState,
    ClaimOutput,
    evidence_fallback_flags,
    evidence_snippet,
    merge_cost,
    record_route,
    sanitize_claim_evidence,
    state_evidence_ids,
)
from quorum.ingestion.adapter import format_technical_context, get_technical_data

_ANALYST_TEMPLATE = load_prompt_template("prompts/v1/analysts.md")

_ROLES = {
    "fundamentals_analyst": (
        "Fundamentals Analyst",
        "fundamentals",
        ("sec_edgar", "yahoo_finance", "transcripts"),
    ),
    "sentiment_analyst": ("Sentiment Analyst", "sentiment", ("social",)),
    "news_analyst": ("News Analyst", "news", ("news",)),
    "technical_analyst": ("Technical Analyst", "technical", ("yahoo_finance",)),
}

# Roles whose subject *is* their source: without it there is nothing to assess, so
# they must not borrow other evidence (filings are not sentiment).
_OWN_EVIDENCE_ONLY = frozenset({"sentiment_analyst"})

_SUMMARY_KEYS = {
    "fundamentals_analyst": "fundamentals_summary",
    "sentiment_analyst": "sentiment_summary",
    "news_analyst": "news_summary",
    "technical_analyst": "technical_summary",
}


def _drafts_to_claims(
    drafts: list[ClaimDraft],
    agent: str,
    stub: bool,
    fallback_flags: list[bool] | None = None,
) -> list[ClaimOutput]:
    flags = fallback_flags or [False] * len(drafts)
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
        for d, fallback in zip(drafts, flags, strict=True)
    ]


def _run_analyst(
    state: AgentState,
    node_name: str,
    *,
    extra_context: str = "",
) -> dict[str, Any]:
    role, role_lower, source_types = _ROLES[node_name]
    ticker = state.get("ticker") or "UNKNOWN"
    trade_date = state.get("trade_date") or ""
    lessons = "; ".join(state.get("lessons_context") or []) or "(none)"

    evidence_ids = state_evidence_ids(state, *source_types)
    if not evidence_ids and node_name in _OWN_EVIDENCE_ONLY:
        return _not_assessed(node_name, ticker, role_lower, source_types)
    if not evidence_ids:
        evidence_ids = [
            str(item.id if hasattr(item, "id") else item.get("id"))
            for item in (state.get("evidence") or [])[:1]
        ]

    if not evidence_ids:
        msg = f"No ingested evidence for {ticker} — cannot produce cited claims"
        raise ValueError(msg)

    gateway = gateway_for_node(node_name)
    evidence_block = evidence_snippet(state, evidence_ids)
    if extra_context:
        evidence_block = f"{extra_context}\n\n{evidence_block}"
    prompt = _ANALYST_TEMPLATE.format(
        role=role,
        role_lower=role_lower,
        ticker=ticker,
        trade_date=trade_date,
        lessons=lessons,
        evidence=evidence_block,
    )
    messages = build_messages(
        f"You are the {role}. Respond with structured analyst output only. {CITE_ONLY_LISTED_IDS}",
        prompt,
    )
    output = gateway.structured(
        AnalystNodeOutput,
        messages,
        context={"ticker": ticker, "agent": node_name, "evidence_ids": evidence_ids},
    )
    normalized = sanitize_claim_evidence(state, output.claims, evidence_ids, agent=node_name)
    flags = evidence_fallback_flags(state, output.claims, normalized)
    claims = _drafts_to_claims(normalized, node_name, gateway.is_stub, flags)
    summary_key = _SUMMARY_KEYS[node_name]
    return {
        summary_key: output.summary,
        "claims": claims,
        "current_agent": node_name,
        "stub_mode": gateway.is_stub,
        **merge_cost(state, gateway.usage.cost_usd),
        **record_route(gateway, node_name),
    }


def _not_assessed(
    node_name: str, ticker: str, role_lower: str, source_types: tuple[str, ...]
) -> dict[str, Any]:
    """No claims and a plain note: the run says it has no signal instead of inventing one."""
    sources = ", ".join(source_types)
    summary = (
        f"Not assessed: no {sources} evidence was ingested for {ticker}, "
        f"so this run has no {role_lower} signal."
    )
    return {_SUMMARY_KEYS[node_name]: summary, "claims": [], "current_agent": node_name}


def fundamentals_analyst_node(state: AgentState) -> dict[str, Any]:
    return _run_analyst(state, "fundamentals_analyst")


def sentiment_analyst_node(state: AgentState) -> dict[str, Any]:
    return _run_analyst(state, "sentiment_analyst")


def news_analyst_node(state: AgentState) -> dict[str, Any]:
    return _run_analyst(state, "news_analyst")


async def technical_analyst_node(state: AgentState) -> dict[str, Any]:
    ticker = state.get("ticker") or "UNKNOWN"
    trade_date = state.get("trade_date") or ""
    evidence_ids = state_evidence_ids(state, "yahoo_finance")
    if not evidence_ids:
        evidence_ids = state_evidence_ids(state, "yahoo_finance", "price", "market")

    technical_data = await get_technical_data(ticker, trade_date)
    extra_context = format_technical_context(technical_data, evidence_ids)
    return _run_analyst(state, "technical_analyst", extra_context=extra_context)
