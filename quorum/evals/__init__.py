"""Quorum eval harness — stub-graph runs over golden panels, and output quality scorers."""

from quorum.evals.harness import EvalReport, EvalResult, run_eval_suite
from quorum.evals.metrics import (
    METRIC_REGISTRY,
    claim_has_evidence,
    conviction_in_range,
    decision_has_dissent,
    stance_present,
)

__all__ = [
    "METRIC_REGISTRY",
    "EvalReport",
    "EvalResult",
    "claim_has_evidence",
    "conviction_in_range",
    "decision_has_dissent",
    "run_eval_suite",
    "stance_present",
]
