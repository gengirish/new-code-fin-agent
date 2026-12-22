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
    dissent = build_review_dissent(resume, state, auto_approved=auto_approved)

    stub = bool(state.get("stub_mode"))
    return FinalDecision(
        rating=resume.action,  # type: ignore[arg-type]
        executive_summary=shorten(thesis, EXECUTIVE_SUMMARY_CHARS),
        investment_thesis=thesis,
        conviction=resume.conviction,
        dissent_summary=dissent,
        stub=stub,
    )


_BULLISH_ACTIONS = frozenset({"buy", "overweight"})
_BEARISH_ACTIONS = frozenset({"sell", "underweight"})


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _draft_dict(state: dict[str, Any]) -> dict[str, Any] | None:
    draft = state.get("draft_decision")
    if isinstance(draft, DecisionDraft):
        return draft.model_dump()
    if isinstance(draft, dict):
        return draft
    return None


def _unadopted_case(action: str, state: dict[str, Any]) -> list[str]:
    """The debate side(s) the approved action did not adopt, plus the risk committee view."""
    bull = (state.get("bull_thesis") or "").strip()
    bear = (state.get("bear_thesis") or "").strip()
    risk = (state.get("risk_assessment") or "").strip()
    parts: list[str] = []
    if action in _BULLISH_ACTIONS:
        if bear:
            parts.append(f"Bear case (not adopted): {_clip(bear, 600)}")
    elif action in _BEARISH_ACTIONS:
        if bull:
            parts.append(f"Bull case (not adopted): {_clip(bull, 600)}")
    else:  # hold: neither side was adopted
        if bull:
            parts.append(f"Bull case (not adopted): {_clip(bull, 400)}")
        if bear:
            parts.append(f"Bear case (not adopted): {_clip(bear, 400)}")
    if risk:
        parts.append(f"Risk committee: {_clip(risk, 400)}")
    return parts


def _review_line(resume: HumanResumeInput, state: dict[str, Any]) -> str:
    draft = _draft_dict(state)
    if draft is None:
        line = f"Reviewer set the decision: {resume.action} ({resume.conviction:.2f})."
    else:
        draft_action = str(draft.get("action") or "").strip().lower()
        draft_conf = draft.get("confidence")
        same_action = draft_action == resume.action
        same_conf = (
            isinstance(draft_conf, int | float) and abs(draft_conf - resume.conviction) < 1e-9
        )
        if same_action and same_conf and not resume.thesis_override:
            line = "Reviewer approved the draft decision unchanged."
        elif same_action and same_conf:
            line = "Reviewer kept the draft decision and replaced the thesis."
        else:
            conf = f"{draft_conf:.2f}" if isinstance(draft_conf, int | float) else "?"
            line = (
                f"Reviewer changed the draft from {draft_action or '?'} ({conf}) "
                f"to {resume.action} ({resume.conviction:.2f})."
            )
            if resume.thesis_override:
                line += " Thesis replaced."
    notes = (resume.notes or "").strip()
    return f"{line} Reviewer notes: {notes}" if notes else line


def build_review_dissent(
    resume: HumanResumeInput,
    state: dict[str, Any],
    *,
    auto_approved: bool = False,
) -> str:
    """Dissent for a decision finalized at the review gate.

    The PM model does not run when a reviewer decides, so the unresolved dissent comes from
    the debate already in state. What the reviewer did is appended, not substituted. A
    machine approval must never be recorded as a human one (D9 memo, question 4).
    """
    parts = _unadopted_case(resume.action, state) or ["No debate dissent was recorded."]
    if auto_approved:
        # The machine label leads, so no reader takes the decision for a reviewed one.
        notes = (resume.notes or "").strip()
        line = STUB_AUTO_APPROVED_DISSENT
        parts.insert(0, f"{line} Analyst notes: {notes}" if notes else line)
    else:
        parts.append(_review_line(resume, state))
    return "\n\n".join(parts)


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
