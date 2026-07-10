"""LangGraph workflow state — typed claims, evidence refs, debate transcripts."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field


class ClaimOutput(BaseModel):
    """Typed claim emitted by every analyst / debate node."""

    text: str
    stance: Literal["bullish", "bearish", "neutral"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(min_length=1)
    agent: str
    stub: bool = False


class DebateRound(BaseModel):
    """One turn in bull/bear or risk-committee debate."""

    round_number: int
    agent: str
    summary: str
    claims: list[ClaimOutput] = Field(default_factory=list)
    stub: bool = False


class EvidenceItem(BaseModel):
    """In-memory evidence reference loaded before the graph run."""

    id: str
    source_type: str
    source_ref: str
    content: str
    span: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DecisionDraft(BaseModel):
    """Trader proposal before risk committee review."""

    action: Literal["buy", "hold", "sell"]
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)
    entry_price: float | None = None
    stop_loss: float | None = None
    position_sizing: str | None = None
    stub: bool = False


class FinalDecision(BaseModel):
    """Portfolio manager output — auditable thesis artifact."""

    rating: Literal["buy", "overweight", "hold", "underweight", "sell"]
    executive_summary: str
    investment_thesis: str
    conviction: float = Field(ge=0.0, le=1.0)
    dissent_summary: str = ""
    price_target: float | None = None
    time_horizon: str | None = None
    stub: bool = False


def add_claims(existing: list[ClaimOutput], new: list[ClaimOutput]) -> list[ClaimOutput]:
    """Reducer: append claims from successive nodes."""
    return list(existing) + list(new)


def add_debate_rounds(
    existing: list[DebateRound],
    new: list[DebateRound],
) -> list[DebateRound]:
    """Reducer: append debate transcript entries."""
    return list(existing) + list(new)


class AgentState(TypedDict, total=False):
    """State carried through the multi-agent analysis graph."""

    run_id: str
    org_id: str
    ticker: str
    trade_date: str

    evidence: list[EvidenceItem]
    claims: Annotated[list[ClaimOutput], add_claims]
    debate_transcripts: Annotated[list[DebateRound], add_debate_rounds]

    fundamentals_summary: str
    sentiment_summary: str
    news_summary: str
    technical_summary: str

    bull_thesis: str
    bear_thesis: str
    debate_rounds: int
    max_debate_rounds: int

    draft_decision: DecisionDraft | None
    risk_assessment: str
    risk_rounds: int
    max_risk_rounds: int

    final_decision: FinalDecision | None
    human_feedback: dict[str, Any] | None
    lessons_context: list[str]

    llm_cost_usd: float
    stub_mode: bool
    messages: Annotated[list[BaseMessage], operator.add]
    current_agent: str

    credibility_scores: dict[str, float]
    source_credibility: list[dict[str, Any]]
    aggregate_credibility: float | None
    contradictions: list[dict[str, Any]]
    confidence_band: str


def state_evidence_ids(state: AgentState, *source_types: str) -> list[str]:
    """Collect evidence ids matching any of the given source types."""
    allowed = {s.lower() for s in source_types}
    ids: list[str] = []
    for item in state.get("evidence") or []:
        ref = item if isinstance(item, EvidenceItem) else EvidenceItem.model_validate(item)
        if ref.source_type.lower() in allowed:
            ids.append(ref.id)
    return ids


def evidence_snippet(state: AgentState, evidence_ids: list[str], limit: int = 6) -> str:
    """Format evidence content for LLM prompts."""
    by_id = {}
    for item in state.get("evidence") or []:
        ref = item if isinstance(item, EvidenceItem) else EvidenceItem.model_validate(item)
        by_id[ref.id] = ref
    lines: list[str] = []
    for eid in evidence_ids[:limit]:
        ref = by_id.get(eid)
        if ref is None:
            continue
        span = f" [{ref.span}]" if ref.span else ""
        lines.append(f"- ({ref.source_type}{span}) {ref.content[:500]}")
    return "\n".join(lines) if lines else "(no evidence spans available)"


def merge_cost(state: AgentState, delta_usd: float) -> dict[str, Any]:
    """Return partial state update incrementing tracked LLM cost."""
    current = float(state.get("llm_cost_usd") or 0.0)
    return {"llm_cost_usd": current + delta_usd}
