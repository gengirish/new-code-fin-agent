"""Run the production analysis graph in stub mode for the CI eval gate.

Everything is offline and free: the LLM and ingestion stubs are forced on whatever
the environment says, so a developer's API keys are never spent, and the adapter's
Redis cache is bypassed so stub market data never lands under a real ticker/date key.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

from quorum.agents.graph import compile_analysis_graph
from quorum.agents.state import EvidenceItem
from quorum.ingestion import adapter as adapter_module

_STUB_FLAGS = ("QUORUM_LLM_STUB", "QUORUM_INGESTION_STUB")
_MAX_DEBATE_ROUNDS = 2
_MAX_RISK_ROUNDS = 1
_EVIDENCE_SOURCES = ("sec_edgar", "transcripts", "yahoo_finance", "news", "social")


@contextmanager
def _offline_stub_env() -> Iterator[None]:
    """Force stub mode and a cache-less adapter, restoring both on exit."""
    saved_flags = {name: os.environ.get(name) for name in _STUB_FLAGS}
    saved_adapter = adapter_module._default_adapter
    os.environ.update(dict.fromkeys(_STUB_FLAGS, "1"))
    adapter_module._default_adapter = adapter_module.MarketDataAdapter(cache=None)
    try:
        yield
    finally:
        adapter_module._default_adapter = saved_adapter
        for name, value in saved_flags.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _panel_evidence(ticker: str, trade_date: str) -> list[EvidenceItem]:
    """One dated item per source type, so every analyst has its own evidence to cite."""
    published = (date.fromisoformat(trade_date) - timedelta(days=7)).isoformat()
    return [
        EvidenceItem(
            id=f"{ticker.lower()}-{source}-0",
            source_type=source,
            source_ref=f"eval:{source}:{ticker}",
            content=f"Eval fixture {source} evidence for {ticker}.",
            span=f"{source} span",
            metadata={"published_at": published},
        )
        for source in _EVIDENCE_SOURCES
    ]


def _dump_all(items: Sequence[Any] | None) -> list[dict[str, Any]]:
    return [item.model_dump() for item in items or []]


async def _run_case(compiled: Any, case: dict[str, Any], trade_date: str) -> dict[str, Any]:
    ticker = str(case["ticker"])
    evidence = _panel_evidence(ticker, trade_date)
    initial = {
        "run_id": f"eval-{ticker.lower()}",
        "org_id": "eval",
        "ticker": ticker,
        "trade_date": trade_date,
        "evidence": evidence,
        "max_debate_rounds": _MAX_DEBATE_ROUNDS,
        "max_risk_rounds": _MAX_RISK_ROUNDS,
        "lessons_context": [],
    }
    node_order: list[str] = []
    final: dict[str, Any] = {}
    async for mode, chunk in compiled.astream(initial, stream_mode=["updates", "values"]):
        if mode == "updates":
            node_order.extend(chunk)
        else:
            final = chunk

    decision = final.get("final_decision")
    return {
        "ticker": ticker,
        "evidence_ids": [item.id for item in evidence],
        "claims": _dump_all(final.get("claims")),
        "debate_transcripts": _dump_all(final.get("debate_transcripts")),
        "final_decision": decision.model_dump() if decision else None,
        "node_order": node_order,
        "stub_mode": final.get("stub_mode"),
        "prices": case.get("prices"),
    }


def run_stub_panel(cases: Sequence[dict[str, Any]], *, trade_date: str) -> list[dict[str, Any]]:
    """Run the graph once per case, returning scoreable outputs in case order."""

    async def _run_all() -> list[dict[str, Any]]:
        # No checkpointer or HITL interrupt: the gate scores the analytical path, and
        # durability and the interrupt are covered by the test suite.
        compiled = compile_analysis_graph(interrupt_before=[])
        return [await _run_case(compiled, case, trade_date) for case in cases]

    with _offline_stub_env():
        return asyncio.run(_run_all())
