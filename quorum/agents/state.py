"""LangGraph workflow state — typed claims, evidence refs, debate transcripts."""

from __future__ import annotations

import logging
import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field

from quorum.domain.credibility import evidence_published_at, resolve_as_of

logger = logging.getLogger(__name__)


class ClaimOutput(BaseModel):
    """Typed claim emitted by every analyst / debate node."""

    text: str
    stance: Literal["bullish", "bearish", "neutral"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(min_length=1)
    agent: str
    stub: bool = False
    # True when the model cited no valid evidence id and the sanitizer attached the
    # run's first evidence item instead: a placeholder ref, not a real citation.
    evidence_fallback: bool = False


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
    # P(beats benchmark over 3m), validated by ``normalize_p_outperform``; None when the
    # PM did not produce one (human overrides, malformed output). Flags record why.
    p_outperform: float | None = None
    p_outperform_flags: list[str] = Field(default_factory=list)
    stub: bool = False


def add_claims(existing: list[ClaimOutput], new: list[ClaimOutput]) -> list[ClaimOutput]:
    """Reducer: append claims from successive nodes."""
    return list(existing) + list(new)


def merge_routes(existing: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    """Reducer: keep the latest model route each node actually used."""
    return {**(existing or {}), **(new or {})}


def add_debate_rounds(
    existing: list[DebateRound],
    new: list[DebateRound],
) -> list[DebateRound]:
    """Reducer: append debate transcript entries."""
    return list(existing) + list(new)


# Classes stored in LangGraph checkpoints (msgpack). The checkpointer deserializes only
# these plus LangGraph's built-in safe types (datetime, UUID, langchain messages, ...):
# anything else in a checkpoint is refused instead of imported. Add a model here when
# AgentState starts carrying it, or paused runs stop resuming; tests/test_checkpoint_serde.py
# fails until you do.
CHECKPOINT_TYPES: tuple[type[BaseModel], ...] = (
    ClaimOutput,
    DebateRound,
    EvidenceItem,
    DecisionDraft,
    FinalDecision,
)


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
    # node name -> "provider/model" that answered (after any retired-model fallback).
    llm_routes: Annotated[dict[str, str], merge_routes]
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
        ref = _as_evidence_item(item)
        if ref.source_type.lower() in allowed:
            ids.append(ref.id)
    return ids


CITE_ONLY_LISTED_IDS = (
    "Cite ONLY evidence ids listed below (the value after `id=`), copied exactly. "
    "Never invent, abbreviate, or reuse ids from elsewhere."
)

_SNIPPET_MAX_ITEMS = 20
_SNIPPET_MAX_CHARS = 6000
_SNIPPET_ITEM_CHARS = 350


def _as_evidence_item(item: Any) -> EvidenceItem:
    return item if isinstance(item, EvidenceItem) else EvidenceItem.model_validate(item)


def _evidence_by_id(state: AgentState) -> dict[str, EvidenceItem]:
    by_id: dict[str, EvidenceItem] = {}
    for item in state.get("evidence") or []:
        ref = _as_evidence_item(item)
        by_id[ref.id] = ref
    return by_id


def _ordered_ids(state: AgentState, ids: list[str], by_id: dict[str, EvidenceItem]) -> list[str]:
    """Order by credibility desc, then recency desc; stable when neither is known.

    Items dated after the run's as-of date sort after dated in-window items.
    """
    scores = state.get("credibility_scores") or {}
    as_of = resolve_as_of(state.get("trade_date"))

    def key(pair: tuple[int, str]) -> tuple[float, float, int]:
        index, eid = pair
        cred = float(scores.get(eid, -1.0)) if scores else 0.0
        published = evidence_published_at(by_id[eid].model_dump())
        in_window = published is not None and published <= as_of
        ts = published.timestamp() if in_window else float("-inf")
        return (-cred, -ts, index)

    return [eid for _, eid in sorted(enumerate(ids), key=key)]


def evidence_snippet(
    state: AgentState,
    evidence_ids: list[str],
    limit: int = _SNIPPET_MAX_ITEMS,
    *,
    max_chars: int = _SNIPPET_MAX_CHARS,
    item_chars: int = _SNIPPET_ITEM_CHARS,
) -> str:
    """Format evidence for LLM prompts, one line per item, each tagged with its citable id.

    Items are ordered by credibility / recency when known, capped at ``limit`` items and a
    ``max_chars`` total budget (the first item is always included), content truncated to
    ``item_chars``.
    """
    by_id = _evidence_by_id(state)
    seen: set[str] = set()
    present: list[str] = []
    for eid in evidence_ids:
        if eid in by_id and eid not in seen:
            seen.add(eid)
            present.append(eid)
    if not present:
        return "(no evidence spans available)"
    lines: list[str] = []
    used = 0
    for eid in _ordered_ids(state, present, by_id)[:limit]:
        ref = by_id[eid]
        label = f"{ref.source_type} · {ref.span}" if ref.span else ref.source_type
        content = " ".join(ref.content.split())
        if len(content) > item_chars:
            content = content[: item_chars - 1].rstrip() + "…"
        line = f"- [id={ref.id}] ({label}) {content}"
        if lines and used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    omitted = len(present) - len(lines)
    footer = f"\n({omitted} lower-ranked evidence items omitted)" if omitted > 0 else ""
    return f"{CITE_ONLY_LISTED_IDS}\n" + "\n".join(lines) + footer


def sanitize_claim_evidence[T: BaseModel](
    state: AgentState,
    drafts: list[T],
    fallback_ids: list[str],
    *,
    agent: str,
) -> list[T]:
    """Keep only model-cited ids that exist in the run's evidence set.

    A claim whose ids are all invalid (or empty) falls back to the first ``fallback_ids``
    entry so every claim still carries >=1 real evidence ref. Dropped ids are logged.
    """
    valid = set(_evidence_by_id(state))
    fallback = [eid for eid in fallback_ids if eid in valid] or [e for e in fallback_ids if e]
    dropped = 0
    fallbacks = 0
    result: list[T] = []
    for draft in drafts:
        cited = list(getattr(draft, "evidence_ids", None) or [])
        kept = list(dict.fromkeys(eid for eid in cited if eid in valid))
        dropped += len(cited) - len([eid for eid in cited if eid in valid])
        if not kept and fallback:
            kept = fallback[:1]
            fallbacks += 1
        if kept != cited:
            draft = draft.model_copy(update={"evidence_ids": kept or cited})
        result.append(draft)
    if dropped or fallbacks:
        logger.warning(
            "claim evidence sanitized agent=%s dropped_ids=%d fallback_claims=%d",
            agent,
            dropped,
            fallbacks,
        )
    return result


def evidence_fallback_flags(
    state: AgentState,
    originals: list[BaseModel],
    sanitized: list[BaseModel],
) -> list[bool]:
    """Per claim: was its evidence ref supplied by the sanitizer's fallback?

    True when none of the ids the model cited exist in the run's evidence set and the
    sanitizer replaced them, so the claim's ref is a placeholder rather than a citation.
    """
    valid = set(_evidence_by_id(state))
    flags: list[bool] = []
    for original, clean in zip(originals, sanitized, strict=True):
        cited = list(getattr(original, "evidence_ids", None) or [])
        kept = list(getattr(clean, "evidence_ids", None) or [])
        flags.append(bool(kept) and kept != cited and not any(eid in valid for eid in cited))
    return flags


def record_route(gateway: Any, node: str) -> dict[str, Any]:
    """Return partial state update recording the provider/model that served ``node``."""
    route = "stub" if gateway.is_stub else f"{gateway.provider}/{gateway.model}"
    return {"llm_routes": {node: route}}


def merge_cost(state: AgentState, delta_usd: float) -> dict[str, Any]:
    """Return partial state update incrementing tracked LLM cost."""
    current = float(state.get("llm_cost_usd") or 0.0)
    return {"llm_cost_usd": current + delta_usd}
