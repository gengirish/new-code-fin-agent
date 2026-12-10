"""Human-in-the-loop helpers — interrupt state, resume payload, PM override."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from quorum.agents.state import ClaimOutput, DecisionDraft, FinalDecision
from quorum.domain.approval import STUB_AUTO_APPROVED_DISSENT
from quorum.domain.claim_identity import claim_key, unique_by_claim_key
from quorum.domain.thesis_text import compose_debate_thesis, shorten

# Headline only; the full text stays in investment_thesis (QA D4).
EXECUTIVE_SUMMARY_CHARS = 500

VALID_RATINGS = frozenset({"buy", "overweight", "hold", "underweight", "sell"})


class HumanResumeInput(BaseModel):
    """Validated analyst override before portfolio manager resumes."""

    action: str = Field(min_length=1)
    conviction: float = Field(ge=0.0, le=1.0)
    thesis_override: str | None = None
    notes: str | None = None

    @field_validator("action")
    @classmethod
    def normalize_action(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in VALID_RATINGS:
            msg = f"action must be one of {sorted(VALID_RATINGS)}"
            raise ValueError(msg)
        return normalized


class InterruptStateSummary(BaseModel):
    """Partial graph state exposed while awaiting human review."""

    run_id: str
    status: str
    pending_nodes: list[str]
    ticker: str
    trade_date: str | None = None
    draft_decision: dict[str, Any] | None = None
    risk_assessment: str | None = None
    bull_thesis: str | None = None
    bear_thesis: str | None = None
    claims_preview: list[dict[str, Any]] = Field(default_factory=list)
    claim_count: int = 0


def build_human_feedback(resume: HumanResumeInput) -> dict[str, Any]:
    return {
        "action": resume.action,
        "conviction": resume.conviction,
        "thesis_override": resume.thesis_override,
        "notes": resume.notes,
    }


def build_human_final_decision(
    resume: HumanResumeInput,
    state: dict[str, Any],
    *,
    auto_approved: bool = False,
) -> FinalDecision:
    """Build auditable PM output from analyst override (or the stub auto-resume)."""
    thesis = resume.thesis_override or _default_thesis_from_state(state)
    notes = (resume.notes or "").strip()
    # A machine approval must never be recorded as a human one (D9 memo, question 4).
    dissent = STUB_AUTO_APPROVED_DISSENT if auto_approved else "Human-in-the-loop override."
    if notes:
        dissent = f"{dissent} Analyst notes: {notes}"

    stub = bool(state.get("stub_mode"))
    return FinalDecision(
        rating=resume.action,  # type: ignore[arg-type]
        executive_summary=shorten(thesis, EXECUTIVE_SUMMARY_CHARS),
        investment_thesis=thesis,
        conviction=resume.conviction,
        dissent_summary=dissent,
        stub=stub,
    )


def summarize_interrupt_state(
    *,
    run_id: str,
    run_status: str,
    pending_nodes: list[str],
    state_values: dict[str, Any],
) -> InterruptStateSummary:
    draft = state_values.get("draft_decision")
    draft_dict: dict[str, Any] | None = None
    if isinstance(draft, DecisionDraft):
        draft_dict = draft.model_dump()
    elif isinstance(draft, dict):
        draft_dict = draft

    # Same identity as persisted /claims rows, so the review header count matches (D3).
    claims = unique_by_claim_key(
        _normalize_claims(state_values.get("claims")),
        lambda c: claim_key(c.agent, c.text, c.stance),
    )
    preview = [_claim_preview(c) for c in claims[:15]]

    return InterruptStateSummary(
        run_id=run_id,
        status=run_status,
        pending_nodes=pending_nodes,
        ticker=str(state_values.get("ticker") or ""),
        trade_date=state_values.get("trade_date"),
        draft_decision=draft_dict,
        risk_assessment=state_values.get("risk_assessment"),
        bull_thesis=state_values.get("bull_thesis"),
        bear_thesis=state_values.get("bear_thesis"),
        claims_preview=preview,
        claim_count=len(claims),
    )


def _default_thesis_from_state(state: dict[str, Any]) -> str:
    bull = (state.get("bull_thesis") or "").strip()
    bear = (state.get("bear_thesis") or "").strip()
    if bull and bear:
        return compose_debate_thesis(bull, bear)
    draft = state.get("draft_decision")
    if isinstance(draft, DecisionDraft):
        return draft.reasoning
    if isinstance(draft, dict):
        reasoning = draft.get("reasoning")
        if reasoning:
            return str(reasoning)
    return "Analyst-approved thesis (no override text provided)."


def _normalize_claims(raw: Any) -> list[ClaimOutput]:
    if not raw:
        return []
    claims: list[ClaimOutput] = []
    for item in raw:
        if isinstance(item, ClaimOutput):
            claims.append(item)
        elif isinstance(item, dict):
            claims.append(ClaimOutput.model_validate(item))
    return claims


def _claim_preview(claim: ClaimOutput) -> dict[str, Any]:
    return {
        "agent": claim.agent,
        "text": claim.text,
        "stance": claim.stance,
        "confidence": claim.confidence,
        "evidence_ids": list(claim.evidence_ids),
    }
