#!/usr/bin/env python
"""Phase III experiment runner — ablation study over the analysis graph.

Runs the production graph and its ablations across a fixed ticker panel, scores
provenance integrity, conviction calibration, 5-day decision accuracy, latency
and metered cost, then writes raw records plus LaTeX tables for the report.

    # offline, free, deterministic (default)
    python scripts/phase3_experiments.py

    # live LLMs, real prices, evidence exported from a real ingestion run
    python scripts/phase3_experiments.py --live --prices-dir docs/phase3/data/prices \
        --evidence-dir docs/phase3/data/evidence

Outputs land in ``docs/phase3/evidence/``: ``runs.jsonl``, ``summary.json``,
``calibration_bins.csv`` and ``tab_*.tex``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.phase3_harness import arms as arms_mod  # noqa: E402
from scripts.phase3_harness import panel as panel_mod  # noqa: E402
from scripts.phase3_harness import report_tables, scoring  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "evidence"
DEFAULT_PRICES = REPO_ROOT / "docs" / "phase3" / "data" / "prices"

# AgentState fields whose reducer appends rather than replaces.
_APPEND_FIELDS = ("claims", "debate_transcripts")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, help="Panel JSON file (default: built-in 20 names)")
    parser.add_argument("--trade-date", default=panel_mod.DEFAULT_TRADE_DATE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--prices-dir", type=Path, default=DEFAULT_PRICES)
    parser.add_argument("--evidence-dir", type=Path, help="Directory of exported <TICKER>.json")
    parser.add_argument(
        "--arms",
        default="full,no_trust,no_debate,no_trust_no_debate",
        help="Comma-separated arm keys",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use real LLM providers and live market data (costs money; not deterministic)",
    )
    parser.add_argument("--max-debate-rounds", type=int, default=2)
    parser.add_argument("--max-risk-rounds", type=int, default=1)
    parser.add_argument("--limit", type=int, help="Only run the first N panel cases")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="With --live: file to read LLM provider keys from (provider keys only)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip (arm, ticker) pairs already present in the output runs.jsonl",
    )
    parser.add_argument(
        "--tables-only",
        action="store_true",
        help="Re-emit LaTeX tables from an existing summary.json without re-running analyses",
    )
    return parser.parse_args()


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
        return "n/a"


_PROVIDER_KEY_NAMES = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_API_KEY_BACKUP",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "NIM_API_KEY",
)


def _load_provider_keys(env_file: Path) -> list[str]:
    """Load only LLM provider keys from a .env file into the process environment.

    ``llm_tiers`` reads ``os.environ`` directly, and pydantic-settings does not
    export into it. Deliberately narrow: DATABASE_URL, REDIS_URL and the stub
    flags are NOT loaded — this process must not reach a database, and the stub
    flags are owned by ``--live``, not by the file.
    """
    loaded: list[str] = []
    if not env_file.is_file():
        return loaded
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        name = name.strip()
        value = value.strip().strip("'\"")
        if name in _PROVIDER_KEY_NAMES and value and not os.environ.get(name):
            os.environ[name] = value
            loaded.append(name)
    return loaded


def _configure_mode(live: bool, env_file: Path | None = None) -> str:
    """Force offline determinism unless --live was passed explicitly."""
    if live:
        if env_file:
            loaded = _load_provider_keys(env_file)
            if loaded:
                print(f"Loaded provider keys from {env_file.name}: {', '.join(loaded)}")
        os.environ.pop("QUORUM_LLM_STUB", None)
        os.environ.pop("QUORUM_INGESTION_STUB", None)
        from quorum.agents.llm_gateway import stub_mode_enabled

        return "stub (no provider keys found)" if stub_mode_enabled() else "live"
    os.environ["QUORUM_LLM_STUB"] = "1"
    os.environ["QUORUM_INGESTION_STUB"] = "1"
    return "stub"


async def _execute_run(
    compiled: Any,
    case: panel_mod.PanelCase,
    evidence: list[Any],
    *,
    max_debate_rounds: int,
    max_risk_rounds: int,
) -> tuple[dict[str, Any], list[str], float]:
    """Run one graph to completion, returning final state, node order and seconds."""
    initial: dict[str, Any] = {
        "run_id": f"phase3-{case.ticker.lower()}",
        "org_id": "phase3-eval",
        "ticker": case.ticker,
        "trade_date": case.trade_date,
        "evidence": evidence,
        "max_debate_rounds": max_debate_rounds,
        "max_risk_rounds": max_risk_rounds,
        "lessons_context": [],
    }
    node_order: list[str] = []
    final: dict[str, Any] = {}
    started = time.perf_counter()
    async for chunk in compiled.astream(initial, stream_mode="updates"):
        for node_name, update in chunk.items():
            node_order.append(node_name)
            if not isinstance(update, dict):
                continue
            for key, value in update.items():
                # `claims` and `debate_transcripts` are append-reducer fields in
                # AgentState: a streamed update carries only that node's slice, so
                # overwriting would keep just the last node's claims.
                if key in _APPEND_FIELDS and isinstance(value, list):
                    final.setdefault(key, []).extend(value)
                else:
                    final[key] = value
    elapsed = time.perf_counter() - started
    return final, node_order, elapsed


def _tables_only(out_dir: Path) -> int:
    """Regenerate LaTeX tables from a previous run's summary.json."""
    summary_path = out_dir / "summary.json"
    if not summary_path.is_file():
        print(f"No summary.json in {out_dir} — run the experiments first.", file=sys.stderr)
        return 1
    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    written = report_tables.write_all(
        out_dir, saved["arms"], saved["calibration_bins"], saved["meta"]
    )
    print("Rewrote: " + ", ".join(p.name for p in written))
    return 0


async def _main() -> int:
    args = _parse_args()
    if args.tables_only:
        return _tables_only(args.out)

    llm_mode = _configure_mode(args.live, args.env_file)

    cases = panel_mod.load_panel(args.panel, args.trade_date)
    if args.limit:
        cases = cases[: args.limit]
    selected = [arms_mod.ARMS[key.strip()] for key in args.arms.split(",") if key.strip()]

    args.out.mkdir(parents=True, exist_ok=True)
    runs_path = args.out / "runs.jsonl"

    # A live panel is a multi-hour job, so every record is appended to runs.jsonl
    # the moment it completes and --resume skips (arm, ticker) pairs already on
    # disk. Without this, a crash or an interrupt three hours in loses everything.
    records: list[dict[str, Any]] = []
    done: set[tuple[str, str]] = set()
    if args.resume and runs_path.is_file():
        for line in runs_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            records.append(row)
            done.add((str(row.get("arm")), str(row.get("ticker"))))
        print(f"Resuming: {len(done)} runs already recorded in {runs_path.name}")
    elif runs_path.exists():
        runs_path.unlink()

    evidence_sources: set[str] = {r["evidence_source"] for r in records if r.get("evidence_source")}
    price_sources: set[str] = {r["price_source"] for r in records if r.get("price_source")}

    def _record(row: dict[str, Any]) -> None:
        records.append(row)
        with runs_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")

    for arm in selected:
        compiled = arms_mod.compile_arm(arm)
        for index, case in enumerate(cases, start=1):
            if (arm.key, case.ticker) in done:
                print(f"[{arm.key}] {index}/{len(cases)} {case.ticker} — done", flush=True)
                continue
            evidence = None
            evidence_source = "synthetic"
            if args.evidence_dir:
                evidence = panel_mod.load_evidence_dir(args.evidence_dir, case)
                if evidence:
                    evidence_source = "ingested"
            if not evidence:
                evidence = panel_mod.synthesize_evidence(case)
            prices, price_source = panel_mod.load_prices(args.prices_dir, case)
            evidence_sources.add(evidence_source)
            price_sources.add(price_source)

            print(f"[{arm.key}] {index}/{len(cases)} {case.ticker} ...", flush=True)
            try:
                final, node_order, elapsed = await _execute_run(
                    compiled,
                    case,
                    evidence,
                    max_debate_rounds=args.max_debate_rounds,
                    max_risk_rounds=args.max_risk_rounds,
                )
            except Exception as exc:  # a failed run is data, not a crash
                print(f"    FAILED: {exc}", flush=True)
                _record(
                    {
                        "ticker": case.ticker,
                        "arm": arm.key,
                        "arm_label": arm.label,
                        "error": str(exc),
                        "was_correct": None,
                        "conviction": None,
                        "claims_total": 0,
                        "claims_cited": 0,
                        "evidence_refs_total": 0,
                        "claims_stance_valid": 0,
                        "dissent_recorded": False,
                        "contradictions_total": 0,
                        "node_executions": 0,
                        "latency_s": 0.0,
                        "llm_cost_usd": 0.0,
                    }
                )
                continue
            _record(
                scoring.score_run(
                    final,
                    node_order,
                    elapsed,
                    case,
                    arm,
                    prices,
                    price_source,
                    evidence_source,
                    llm_mode,
                )
            )

    per_arm = {arm.key: scoring.aggregate(records, arm) for arm in selected}
    per_arm = {key: value for key, value in per_arm.items() if value}
    bins = scoring.calibration_bins(records, selected[0].key)

    from quorum.evals.backtest import HOLD_BAND_PCT

    meta = {
        "panel_size": len(cases),
        "sectors": len({c.sector for c in cases}),
        "trade_date": args.trade_date,
        "arms": [arm.key for arm in selected],
        "llm_mode": llm_mode,
        "evidence_source": "/".join(sorted(evidence_sources)) or "synthetic",
        "price_source": "/".join(sorted(price_sources)) or "synthetic",
        "hold_band_pct": HOLD_BAND_PCT,
        "max_debate_rounds": args.max_debate_rounds,
        "max_risk_rounds": args.max_risk_rounds,
        "total_runs": len(records),
        "failed_runs": sum(1 for r in records if r.get("error")),
        "git_commit": _git_commit(),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    with (args.out / "runs.jsonl").open("w", encoding="utf-8") as handle:
        for row in records:
            handle.write(json.dumps(row) + "\n")
    (args.out / "summary.json").write_text(
        json.dumps({"meta": meta, "arms": per_arm, "calibration_bins": bins}, indent=2),
        encoding="utf-8",
    )
    with (args.out / "calibration_bins.csv").open("w", encoding="utf-8") as handle:
        handle.write("lower,upper,count,mean_conviction,accuracy,gap\n")
        for row in bins:
            handle.write(
                f"{row['lower']},{row['upper']},{row['count']},"
                f"{row['mean_conviction'] or ''},{row['accuracy'] or ''},{row['gap'] or ''}\n"
            )
    written = report_tables.write_all(args.out, per_arm, bins, meta)

    print(f"\nMode: LLM={meta['llm_mode']}  evidence={meta['evidence_source']}  "
          f"prices={meta['price_source']}")
    print(f"Runs: {meta['total_runs']} ({meta['failed_runs']} failed)")
    for key, agg in per_arm.items():
        print(
            f"  {key:<20} acc={agg['decision_accuracy_5d']}  "
            f"kappa={agg['mean_conviction']}  cited={agg['claims_with_evidence_rate']}"
        )
    print("Wrote: " + ", ".join(p.name for p in written))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
