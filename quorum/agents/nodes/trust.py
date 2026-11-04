"""Trust layer nodes — credibility scoring and contradiction detection."""

from __future__ import annotations

from typing import Any

from quorum.agents.state import AgentState
from quorum.domain.contradictions import find_contradictions, quorum_state_to_detector_input
from quorum.domain.credibility import aggregate_credibility, score_evidence_items


def credibility_scorer_node(state: AgentState) -> dict[str, Any]:
    """Score all evidence after analysts complete — before debate."""
    evidence = state.get("evidence") or []
    scored, scores = score_evidence_items(evidence, as_of=state.get("trade_date"))
    return {
        "source_credibility": scored,
        "credibility_scores": scores,
        "aggregate_credibility": aggregate_credibility(scored),
        "current_agent": "credibility_scorer",
    }


def contradiction_detector_node(state: AgentState) -> dict[str, Any]:
    """Detect bull/bear and cross-analyst contradictions before PM."""
    view = quorum_state_to_detector_input(dict(state))
    if state.get("source_credibility"):
        view["source_credibility"] = state.get("source_credibility")
    contradictions, confidence_band = find_contradictions(view)
    return {
        "contradictions": contradictions,
        "confidence_band": confidence_band,
        "current_agent": "contradiction_detector",
    }
