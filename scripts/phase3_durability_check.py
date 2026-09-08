#!/usr/bin/env python
"""Verify that an interrupted analysis resumes from its checkpoint, not from the start.

This is the durability claim of Section 3.6 turned into a measurement. It runs the
*production* graph — the real topology, the real Postgres checkpointer, the real
``interrupt_before=["portfolio_manager"]`` human-in-the-loop boundary — then discards the
compiled graph and connection pool entirely to simulate a worker restart, rebuilds from
scratch, and resumes the same thread.

The assertion that matters: after the restart the analyst, debate and risk nodes must NOT
execute again. If they do, state was replayed rather than restored and the checkpointer is
decorative.

Runs in stub mode by default — durability is a property of the checkpointer, not of model
quality, so there is no reason to spend tokens on it.

    docker compose up -d postgres
    DATABASE_URL=postgresql+asyncpg://quorum:quorum@localhost:5432/quorum \
        python scripts/phase3_durability_check.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "evidence"
# Nodes that run before the human-in-the-loop interrupt; none may re-run on resume.
PRE_INTERRUPT_NODES = {
    "fundamentals_analyst",
    "sentiment_analyst",
    "news_analyst",
    "technical_analyst",
    "credibility_scorer",
    "bull_researcher",
    "bear_researcher",
    "trader",
    "risk_aggressive",
    "risk_conservative",
    "risk_neutral",
    "contradiction_detector",
}


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--trade-date", default="2026-06-01")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="Postgres URL (default: $DATABASE_URL)",
    )
    return parser.parse_args()


async def _open_checkpointer(database_url: str) -> tuple[Any, Any]:
    """Open a fresh pool + checkpointer, exactly as the worker does at startup."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool
    from quorum.agents.graph_runtime import _normalize_psycopg_conninfo

    pool = AsyncConnectionPool(
        conninfo=_normalize_psycopg_conninfo(database_url),
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        min_size=0,
        max_size=4,
        open=False,
        timeout=30.0,
    )
    await pool.open()
    saver = AsyncPostgresSaver(pool)
    await saver.setup()
    return pool, saver


async def _main() -> int:
    args = _parse_args()
    if not args.database_url:
        print("DATABASE_URL is required (docker compose up -d postgres).", file=sys.stderr)
        return 1

    # Durability, not model quality — keep it offline and free.
    os.environ["QUORUM_LLM_STUB"] = "1"
    os.environ["QUORUM_INGESTION_STUB"] = "1"

    from quorum.agents.graph import compile_analysis_graph
    from scripts.phase3_harness import panel as panel_mod

    case = panel_mod.PanelCase(args.ticker.upper(), "probe", args.trade_date)
    evidence = panel_mod.synthesize_evidence(case)
    thread_id = f"durability-{uuid.uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}

    # ---- Phase 1: run until the human-in-the-loop interrupt -------------------
    pool, saver = await _open_checkpointer(args.database_url)
    graph = compile_analysis_graph(checkpointer=saver)  # production interrupt config
    first_nodes: list[str] = []
    initial = {
        "run_id": thread_id,
        "org_id": "durability-probe",
        "ticker": case.ticker,
        "trade_date": case.trade_date,
        "evidence": evidence,
        "max_debate_rounds": 2,
        "max_risk_rounds": 1,
        "lessons_context": [],
    }
    async for chunk in graph.astream(initial, config, stream_mode="updates"):
        first_nodes.extend(chunk.keys())

    snapshot = await graph.aget_state(config)
    claims_at_interrupt = len(snapshot.values.get("claims") or [])
    next_nodes = list(snapshot.next)

    # ---- Simulate a worker restart: drop the graph and the pool entirely ------
    await pool.close()
    del graph, saver, pool

    # ---- Phase 2: rebuild from nothing and resume the same thread -------------
    pool2, saver2 = await _open_checkpointer(args.database_url)
    graph2 = compile_analysis_graph(checkpointer=saver2)

    restored = await graph2.aget_state(config)
    claims_after_restart = len(restored.values.get("claims") or [])

    resumed_nodes: list[str] = []
    async for chunk in graph2.astream(None, config, stream_mode="updates"):
        resumed_nodes.extend(chunk.keys())

    final_state = await graph2.aget_state(config)
    decision = final_state.values.get("final_decision")
    await pool2.close()

    replayed = sorted(set(resumed_nodes) & PRE_INTERRUPT_NODES)
    result = {
        "thread_id": thread_id,
        "nodes_before_interrupt": len(first_nodes),
        "interrupted_before": next_nodes,
        "claims_at_interrupt": claims_at_interrupt,
        "claims_after_restart": claims_after_restart,
        "state_survived_restart": claims_after_restart == claims_at_interrupt > 0,
        "nodes_after_resume": resumed_nodes,
        "pre_interrupt_nodes_replayed": replayed,
        "no_work_replayed": not replayed,
        "completed_after_resume": decision is not None,
    }
    passed = (
        result["state_survived_restart"]
        and result["no_work_replayed"]
        and result["completed_after_resume"]
    )
    result["passed"] = passed

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "durability_check.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )

    print(f"nodes before interrupt : {result['nodes_before_interrupt']}")
    print(f"interrupted before     : {next_nodes}")
    print(f"claims at interrupt    : {claims_at_interrupt}")
    print(f"claims after restart   : {claims_after_restart}")
    print(f"nodes run on resume    : {resumed_nodes}")
    print(f"pre-interrupt replayed : {replayed or 'none'}")
    print(f"completed after resume : {result['completed_after_resume']}")
    print(f"\n{'PASS' if passed else 'FAIL'} — wrote {args.out / 'durability_check.json'}")
    return 0 if passed else 1


if __name__ == "__main__":
    # psycopg's async driver cannot run on Windows' default ProactorEventLoop; without
    # this the pool never yields a connection and times out. Worth knowing beyond this
    # script: graph_runtime catches that failure and falls back to MemorySaver, so a
    # Windows dev machine silently loses durability rather than reporting it.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(_main()))
