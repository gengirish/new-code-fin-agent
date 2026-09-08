"""Scoring and aggregation for Phase III experiment records.

Turns one finished graph run into a flat record (provenance counts, decision,
trust-layer state, backtest outcome), then rolls records up per arm into the
means, accuracy, Brier score and expected calibration error the report tables
consume.
"""

from __future__ import annotations

import statistics
from typing import Any

from scripts.phase3_harness import arms as arms_mod
from scripts.phase3_harness import panel as panel_mod
from scripts.phase3_harness import report_tables


def score_run(
    final: dict[str, Any],
    node_order: list[str],
    elapsed: float,
    case: panel_mod.PanelCase,
    arm: arms_mod.Arm,
    prices: list[float],
    price_source: str,
    evidence_source: str,
    llm_mode: str,
) -> dict[str, Any]:
    from quorum.domain.rating import rating_to_action
    from quorum.evals.backtest import backtest_from_output
    from quorum.evals.metrics import VALID_STANCES

    claims = final.get("claims") or []
    claim_rows = [c.model_dump() if hasattr(c, "model_dump") else c for c in claims]
    cited = [row for row in claim_rows if row.get("evidence_ids")]
    evidence_counts = [len(row.get("evidence_ids") or []) for row in claim_rows]
    stance_ok = [
        row for row in claim_rows if str(row.get("stance", "")).lower() in VALID_STANCES
    ]

    decision = final.get("final_decision")
    decision_row = decision.model_dump() if hasattr(decision, "model_dump") else (decision or {})
    contradictions = final.get("contradictions") or []

    # backtest._RATING_TO_ACTION only knows the 3-tier scale, so it returns None
    # for the 5-tier ratings the PM actually emits ("overweight"/"underweight").
    # Collapse with the domain's own rule and hand the backtest an explicit action.
    rating = decision_row.get("rating")
    output = {
        "ticker": case.ticker,
        "prices": prices,
        "trade_index": 0,
        "action": rating_to_action(rating).upper() if rating else None,
        "final_decision": decision_row,
    }
    backtest = backtest_from_output(output)

    return {
        "ticker": case.ticker,
        "sector": case.sector,
        "trade_date": case.trade_date,
        "arm": arm.key,
        "arm_label": arm.label,
        "llm_mode": llm_mode,
        "evidence_source": evidence_source,
        "price_source": price_source,
        "stub_mode": bool(final.get("stub_mode")),
        "node_executions": len(node_order),
        "node_order": node_order,
        "latency_s": round(elapsed, 4),
        "llm_cost_usd": round(float(final.get("llm_cost_usd") or 0.0), 8),
        "claims_total": len(claim_rows),
        "claims_cited": len(cited),
        "evidence_refs_total": sum(evidence_counts),
        "claims_stance_valid": len(stance_ok),
        "rating": decision_row.get("rating"),
        "conviction": decision_row.get("conviction"),
        "dissent_recorded": bool(str(decision_row.get("dissent_summary") or "").strip()),
        "confidence_band": final.get("confidence_band"),
        "aggregate_credibility": final.get("aggregate_credibility"),
        "contradictions_total": len(contradictions),
        "contradictions_high": sum(
            1 for row in contradictions if str(row.get("severity")) == "high"
        ),
        "predicted_action": backtest["predicted_action"],
        "forward_return_5d": backtest["forward_return_5d"],
        "was_correct": backtest["was_correct"],
    }


def aggregate(records: list[dict[str, Any]], arm: arms_mod.Arm) -> dict[str, Any]:
    rows = [r for r in records if r["arm"] == arm.key]
    if not rows:
        return {}
    convictions = [float(r["conviction"]) for r in rows if r["conviction"] is not None]
    latencies = sorted(r["latency_s"] for r in rows)
    decidable = [r for r in rows if r["was_correct"] is not None]
    claims_total = sum(r["claims_total"] for r in rows)

    def _p(pct: float) -> float:
        if not latencies:
            return 0.0
        idx = min(len(latencies) - 1, int(round(pct * (len(latencies) - 1))))
        return latencies[idx]

    # Brier score and ECE treat conviction as P(the recommended action is correct).
    scored = [
        (float(r["conviction"]), 1.0 if r["was_correct"] else 0.0)
        for r in decidable
        if r["conviction"] is not None
    ]
    brier = statistics.fmean((p - y) ** 2 for p, y in scored) if scored else None
    ece = expected_calibration_error(scored) if scored else None

    return {
        "key": arm.key,
        "label": arm.label,
        "description": arm.description,
        "runs": len(rows),
        "total_claims": claims_total,
        "claims_with_evidence_rate": (
            sum(r["claims_cited"] for r in rows) / claims_total if claims_total else None
        ),
        "mean_evidence_per_claim": (
            sum(r["evidence_refs_total"] for r in rows) / claims_total if claims_total else None
        ),
        "stance_valid_rate": (
            sum(r["claims_stance_valid"] for r in rows) / claims_total if claims_total else None
        ),
        "dissent_recorded_rate": sum(1 for r in rows if r["dissent_recorded"]) / len(rows),
        "mean_conviction": statistics.fmean(convictions) if convictions else None,
        "conviction_sd": statistics.pstdev(convictions) if len(convictions) > 1 else 0.0,
        "mean_contradictions": statistics.fmean(r["contradictions_total"] for r in rows),
        "decision_accuracy_5d": (
            sum(1 for r in decidable if r["was_correct"]) / len(decidable) if decidable else None
        ),
        "decidable_cases": len(decidable),
        "brier_score": brier,
        "expected_calibration_error": ece,
        "mean_node_executions": round(statistics.fmean(r["node_executions"] for r in rows)),
        "latency_p50_s": _p(0.50),
        "latency_p95_s": _p(0.95),
        "mean_cost_usd": statistics.fmean(r["llm_cost_usd"] for r in rows),
    }


def expected_calibration_error(scored: list[tuple[float, float]]) -> float:
    total = len(scored)
    error = 0.0
    for lower, upper in report_tables.CALIBRATION_BINS:
        bucket = [(p, y) for p, y in scored if lower <= p < upper]
        if not bucket:
            continue
        mean_p = statistics.fmean(p for p, _ in bucket)
        mean_y = statistics.fmean(y for _, y in bucket)
        error += (len(bucket) / total) * abs(mean_p - mean_y)
    return error


def calibration_bins(records: list[dict[str, Any]], arm_key: str) -> list[dict[str, Any]]:
    rows = [
        r
        for r in records
        if r["arm"] == arm_key and r["was_correct"] is not None and r["conviction"] is not None
    ]
    bins = []
    for lower, upper in report_tables.CALIBRATION_BINS:
        bucket = [r for r in rows if lower <= float(r["conviction"]) < upper]
        if not bucket:
            bins.append(
                {
                    "lower": lower,
                    "upper": min(upper, 1.0),
                    "count": 0,
                    "mean_conviction": None,
                    "accuracy": None,
                    "gap": None,
                }
            )
            continue
        mean_conviction = statistics.fmean(float(r["conviction"]) for r in bucket)
        accuracy = sum(1 for r in bucket if r["was_correct"]) / len(bucket)
        bins.append(
            {
                "lower": lower,
                "upper": min(upper, 1.0),
                "count": len(bucket),
                "mean_conviction": mean_conviction,
                "accuracy": accuracy,
                "gap": mean_conviction - accuracy,
            }
        )
    return bins


