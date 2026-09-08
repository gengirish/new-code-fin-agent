#!/usr/bin/env python
"""Recompute summary.json and the LaTeX tables from an existing runs.jsonl.

``phase3_experiments.py --tables-only`` re-emits tables from ``summary.json``, which
does not help when ``summary.json`` itself is stale: if ``runs.jsonl`` was replaced by a
later experiment (for example, swapping a synthetic evidence corpus for an ingested one)
but the aggregation was never re-run, the report's tables describe a different
experiment from the one its prose describes.

This script closes that gap. It re-aggregates from the per-run records, which are the
primary artifact, using the same shipped ``scoring`` and ``report_tables`` code the
experiment driver uses -- so the numbers are produced by the same path, not
re-implemented here.

    python scripts/phase3_reaggregate.py                    # docs/phase3/evidence
    python scripts/phase3_reaggregate.py --check            # report drift, write nothing

``--check`` exits non-zero when the regenerated aggregate differs from the stored one,
which makes it usable as a pre-submission guard.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.phase3_harness import arms as arms_mod  # noqa: E402
from scripts.phase3_harness import report_tables, scoring  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "evidence"


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def _load_runs(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _tags(records: list[dict], field: str, default: str) -> str:
    """Join the distinct provenance tags the runs carry, as the driver does."""
    values = sorted({r[field] for r in records if r.get(field)})
    return "/".join(values) or default


def _build(records: list[dict], hold_band: float, meta_seed: dict) -> dict:
    arm_keys = sorted({r["arm"] for r in records}, key=lambda k: list(arms_mod.ARMS).index(k))
    selected = [arms_mod.ARMS[k] for k in arm_keys]

    per_arm = {arm.key: scoring.aggregate(records, arm) for arm in selected}
    per_arm = {k: v for k, v in per_arm.items() if v}
    bins = scoring.calibration_bins(records, selected[0].key)

    meta = {
        "panel_size": len({r["ticker"] for r in records}),
        "sectors": len({r["sector"] for r in records if r.get("sector")}),
        "trade_date": meta_seed.get("trade_date"),
        "arms": arm_keys,
        "llm_mode": _tags(records, "llm_mode", "stub"),
        "evidence_source": _tags(records, "evidence_source", "synthetic"),
        "price_source": _tags(records, "price_source", "synthetic"),
        "hold_band_pct": hold_band,
        "max_debate_rounds": meta_seed.get("max_debate_rounds"),
        "max_risk_rounds": meta_seed.get("max_risk_rounds"),
        "total_runs": len(records),
        "failed_runs": sum(1 for r in records if r.get("error")),
        "git_commit": meta_seed.get("git_commit") or _git_commit(),
        "generated_at": meta_seed.get("generated_at"),
        "reaggregated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "reaggregated_from": "runs.jsonl",
    }
    return {"meta": meta, "arms": per_arm, "calibration_bins": bins}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="Report drift, write nothing")
    args = ap.parse_args()

    runs_path = args.out / "runs.jsonl"
    if not runs_path.is_file():
        print(f"No runs.jsonl in {args.out}", file=sys.stderr)
        return 1

    records = _load_runs(runs_path)
    summary_path = args.out / "summary.json"
    stored = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    seed = stored.get("meta", {})

    from quorum.evals.backtest import HOLD_BAND_PCT

    fresh = _build(records, HOLD_BAND_PCT, seed)

    drift = []
    for key, arm in fresh["arms"].items():
        old = stored.get("arms", {}).get(key, {})
        for field in ("runs", "total_claims", "mean_evidence_per_claim", "mean_conviction",
                      "decision_accuracy_5d", "latency_p50_s", "mean_cost_usd"):
            new_v, old_v = arm.get(field), old.get(field)
            changed = old_v is None or new_v != old_v
            if isinstance(new_v, float) and isinstance(old_v, float):
                changed = abs(new_v - old_v) > 1e-9
            if changed:
                drift.append(f"  {key}.{field}: stored={old_v} -> recomputed={new_v}")
    for field in ("evidence_source", "llm_mode", "price_source", "total_runs"):
        if seed.get(field) != fresh["meta"][field]:
            drift.append(
                f"  meta.{field}: stored={seed.get(field)} "
                f"-> recomputed={fresh['meta'][field]}"
            )

    if drift:
        print("Aggregate does not match runs.jsonl:", file=sys.stderr)
        print("\n".join(drift), file=sys.stderr)
    else:
        print("summary.json is consistent with runs.jsonl.")

    if args.check:
        return 1 if drift else 0

    summary_path.write_text(json.dumps(fresh, indent=2), encoding="utf-8")
    with (args.out / "calibration_bins.csv").open("w", encoding="utf-8") as handle:
        handle.write("lower,upper,count,mean_conviction,accuracy,gap\n")
        for row in fresh["calibration_bins"]:
            handle.write(
                f"{row['lower']},{row['upper']},{row['count']},"
                f"{row['mean_conviction'] or ''},{row['accuracy'] or ''},{row['gap'] or ''}\n"
            )
    written = report_tables.write_all(
        args.out, fresh["arms"], fresh["calibration_bins"], fresh["meta"]
    )
    print("Rewrote: summary.json, calibration_bins.csv, " + ", ".join(p.name for p in written))
    print(
        f"Mode: LLM={fresh['meta']['llm_mode']}  evidence={fresh['meta']['evidence_source']}  "
        f"prices={fresh['meta']['price_source']}  runs={fresh['meta']['total_runs']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
