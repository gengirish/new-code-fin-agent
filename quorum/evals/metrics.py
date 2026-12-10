"""Eval metric scorers for agent run outputs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

VALID_STANCES = frozenset({"bullish", "bearish", "neutral"})

# Hand-written on purpose: deriving this from the graph would let a dropped node
# pass. Assumes the gate's 2 debate rounds and 1 risk round.
EXPECTED_NODE_ORDER = (
    "fundamentals_analyst",
    "sentiment_analyst",
    "news_analyst",
    "technical_analyst",
    "credibility_scorer",
    "bull_researcher",
    "bear_researcher",
    "bull_researcher",
    "bear_researcher",
    "trader",
    "risk_aggressive",
    "risk_conservative",
    "risk_neutral",
    "contradiction_detector",
    "portfolio_manager",
)


def _claims(run: dict[str, Any]) -> list[dict[str, Any]]:
    raw = run.get("claims") or []
    return [item for item in raw if isinstance(item, dict)]


def claim_has_evidence(run: dict[str, Any]) -> bool:
    """Every claim must cite at least one evidence id."""
    claims = _claims(run)
    if not claims:
        return False
    return all(bool(claim.get("evidence_ids")) for claim in claims)


def claim_evidence_exists(run: dict[str, Any]) -> bool:
    """Every id cited by a claim or debate turn must be in the run's evidence set."""
    claims = _claims(run)
    if not claims:
        return False
    known = set(run.get("evidence_ids") or [])
    for turn in run.get("debate_transcripts") or []:
        claims = claims + [item for item in turn.get("claims") or [] if isinstance(item, dict)]
    return all(set(claim.get("evidence_ids") or []) <= known for claim in claims)


def stance_present(run: dict[str, Any]) -> bool:
    """Every claim must include a valid stance."""
    claims = _claims(run)
    if not claims:
        return False
    return all(str(claim.get("stance", "")).lower() in VALID_STANCES for claim in claims)


def conviction_in_range(run: dict[str, Any]) -> bool:
    """Final decision conviction must be present and within [0, 1]."""
    decision = run.get("final_decision")
    if not isinstance(decision, dict):
        return False
    conviction = decision.get("conviction")
    if conviction is None:
        return False
    try:
        value = float(conviction)
    except (TypeError, ValueError):
        return False
    return 0.0 <= value <= 1.0


def p_outperform_in_range(run: dict[str, Any]) -> bool:
    """Final decision must carry a finite ``p_outperform`` within [0, 1].

    A stub run must also label it: its flags must include ``stub`` so the value can be
    excluded from every published metric.
    """
    decision = run.get("final_decision")
    if not isinstance(decision, dict):
        return False
    raw = decision.get("p_outperform")
    if raw is None or isinstance(raw, bool):
        return False
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return False
    if not 0.0 <= value <= 1.0:
        return False
    if run.get("stub_mode") is True:
        return "stub" in (decision.get("p_outperform_flags") or [])
    return True


def decision_has_dissent(run: dict[str, Any]) -> bool:
    """Portfolio manager output must record dissent summary."""
    decision = run.get("final_decision")
    if not isinstance(decision, dict):
        return False
    dissent = decision.get("dissent_summary")
    return isinstance(dissent, str) and bool(dissent.strip())


def node_order_matches(run: dict[str, Any]) -> bool:
    """The graph must execute every stage of the fixed topology, in order."""
    return tuple(run.get("node_order") or ()) == EXPECTED_NODE_ORDER


def stub_labeled(run: dict[str, Any]) -> bool:
    """A stub run must label its state, every claim, and the final decision as stub."""
    claims = _claims(run)
    decision = run.get("final_decision")
    if not claims or not isinstance(decision, dict):
        return False
    return (
        run.get("stub_mode") is True
        and decision.get("stub") is True
        and all(claim.get("stub") is True for claim in claims)
    )


MetricFn = Callable[[dict[str, Any]], bool]

METRIC_REGISTRY: dict[str, MetricFn] = {
    "claim_has_evidence": claim_has_evidence,
    "claim_evidence_exists": claim_evidence_exists,
    "stance_present": stance_present,
    "conviction_in_range": conviction_in_range,
    "p_outperform_in_range": p_outperform_in_range,
    "decision_has_dissent": decision_has_dissent,
    "node_order_matches": node_order_matches,
    "stub_labeled": stub_labeled,
}
