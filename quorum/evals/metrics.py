"""Eval metric scorers for agent run outputs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

VALID_STANCES = frozenset({"bullish", "bearish", "neutral"})


def _claims(run: dict[str, Any]) -> list[dict[str, Any]]:
    raw = run.get("claims") or []
    return [item for item in raw if isinstance(item, dict)]


def claim_has_evidence(run: dict[str, Any]) -> bool:
    """Every claim must cite at least one evidence id."""
    claims = _claims(run)
    if not claims:
        return False
    return all(bool(claim.get("evidence_ids")) for claim in claims)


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


def decision_has_dissent(run: dict[str, Any]) -> bool:
    """Portfolio manager output must record dissent summary."""
    decision = run.get("final_decision")
    if not isinstance(decision, dict):
        return False
    dissent = decision.get("dissent_summary")
    return isinstance(dissent, str) and bool(dissent.strip())


MetricFn = Callable[[dict[str, Any]], bool]

METRIC_REGISTRY: dict[str, MetricFn] = {
    "claim_has_evidence": claim_has_evidence,
    "stance_present": stance_present,
    "conviction_in_range": conviction_in_range,
    "decision_has_dissent": decision_has_dissent,
}
