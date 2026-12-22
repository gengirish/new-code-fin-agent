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


BULLISH_RATINGS = frozenset({"buy", "overweight"})
BEARISH_RATINGS = frozenset({"sell", "underweight"})


def draft_of(state: dict[str, Any]) -> dict[str, Any] | None:
    """The trader's draft the review paused on, as a plain dict (None if there was none)."""
    draft = state.get("draft_decision")
    if isinstance(draft, DecisionDraft):
        return draft.model_dump()
    if isinstance(draft, dict):
        return draft
    return None


def review_provenance(resume: HumanResumeInput, state: dict[str, Any]) -> dict[str, Any]:
    """What the agents proposed next to what the reviewer submitted.

    Without this the record shows only the submitted decision, so a reviewer turning the
    agents' HOLD into a SELL is indistinguishable from approving the agents' SELL.
    """
    draft = draft_of(state) or {}
    raw_action = draft.get("action")
    draft_action = str(raw_action).strip().lower() if raw_action else None
    raw_conviction = draft.get("confidence")
    draft_conviction = float(raw_conviction) if isinstance(raw_conviction, int | float) else None
    return {
        "draft_action": draft_action,
        "draft_conviction": draft_conviction,
        "changed_action": draft_action is not None and draft_action != resume.action,
        "changed_conviction": draft_conviction is not None
        and abs(draft_conviction - resume.conviction) > 0.005,
    }


def _review_line(resume: HumanResumeInput, provenance: dict[str, Any]) -> str:
    submitted = f"{resume.action.upper()} ({resume.conviction:.0%})"
    draft_action = provenance.get("draft_action")
    if not draft_action:
        return f"Reviewer submitted {submitted}; the agents produced no draft."
    draft_conviction = provenance.get("draft_conviction")
    proposed = draft_action.upper() + (
        f" ({draft_conviction:.0%})" if draft_conviction is not None else ""
    )
    if provenance.get("changed_action") or provenance.get("changed_conviction"):
        return f"Reviewer changed the agents' {proposed} to {submitted}."
    return f"Reviewer approved the agents' {proposed}."


def build_human_final_decision(
    resume: HumanResumeInput,
    state: dict[str, Any],
    *,
    auto_approved: bool = False,
) -> FinalDecision:
    """Build auditable PM output from analyst override (or the stub auto-resume).

    The thesis argues for the submitted action and the dissent keeps the opposing case, so
    a SELL never carries a thesis that opens "Bull case: …" and the bear/risk arguments are
    not lost behind the review note.
    """
    thesis = resume.thesis_override or _thesis_for_action(state, resume.action)
    notes = (resume.notes or "").strip()
    # A machine approval must never be recorded as a human one (D9 memo, question 4).
    parts = [
        STUB_AUTO_APPROVED_DISSENT
        if auto_approved
        else _review_line(resume, review_provenance(resume, state))
    ]
    if notes:
        parts.append(f"Analyst notes: {notes}")
    if opposing := _opposing_case(state, resume.action):
        parts.append(f"Opposing case: {opposing}")

    stub = bool(state.get("stub_mode"))
    return FinalDecision(
        rating=resume.action,  # type: ignore[arg-type]
        executive_summary=shorten(thesis, EXECUTIVE_SUMMARY_CHARS),
        investment_thesis=thesis,
        conviction=resume.conviction,
        dissent_summary="\n\n".join(parts),
        stub=stub,
    )


def summarize_interrupt_state(
    *,
    run_id: str,
    run_status: str,
    pending_nodes: list[str],
    state_values: dict[str, Any],
) -> InterruptStateSummary:
    draft_dict = draft_of(state_values)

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


def _case(state: dict[str, Any], key: str) -> str:
    return str(state.get(key) or "").strip()


def _thesis_for_action(state: dict[str, Any], action: str) -> str:
    bull, bear = _case(state, "bull_thesis"), _case(state, "bear_thesis")
    if action in BULLISH_RATINGS and bull:
        return bull
    if action in BEARISH_RATINGS and bear:
        return bear
    if bull and bear:
        return compose_debate_thesis(bull, bear)
    reasoning = (draft_of(state) or {}).get("reasoning")
    if reasoning:
        return str(reasoning)
    return bull or bear or "Analyst-approved thesis (no override text provided)."


def _opposing_case(state: dict[str, Any], action: str) -> str:
    """The argument against the submitted action; for HOLD, the risk team's assessment."""
    if action in BULLISH_RATINGS:
        return _case(state, "bear_thesis")
    if action in BEARISH_RATINGS:
        return _case(state, "bull_thesis")
    return _case(state, "risk_assessment")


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
