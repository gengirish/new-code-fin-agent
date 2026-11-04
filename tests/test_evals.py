"""Eval metric scorers, and the gate that runs them on real stub-graph output."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from quorum.agents import llm_gateway
from quorum.agents.nodes import analysts
from quorum.agents.schemas import AnalystNodeOutput
from quorum.evals.harness import discover_fixtures, run_eval_suite, score_fixture, score_panel
from quorum.evals.metrics import (
    EXPECTED_NODE_ORDER,
    claim_evidence_exists,
    claim_has_evidence,
    conviction_in_range,
    decision_has_dissent,
    node_order_matches,
    stance_present,
    stub_labeled,
)
from quorum.evals.stub_graph import run_stub_panel
from quorum.ingestion import adapter as adapter_module

_GOLDEN_DIR = Path(__file__).resolve().parents[1] / "quorum" / "evals" / "golden"
_UP = [100.0, 100.0, 100.0, 100.0, 100.0, 110.0]
_FLAT = [100.0] * 6


def _claim(**overrides: Any) -> dict[str, Any]:
    return {"text": "x", "stance": "neutral", "evidence_ids": ["ev-1"], "stub": True, **overrides}


def _panel(**overrides: Any) -> dict[str, Any]:
    return {
        "trade_date": "2026-06-01",
        "metrics": ["claim_evidence_exists", "node_order_matches", "stub_labeled"],
        "min_decision_accuracy_5d": 0.0,
        "cases": [{"ticker": "AAPL", "prices": _FLAT}, {"ticker": "JPM", "prices": _UP}],
        **overrides,
    }


def _failed(results: list[Any]) -> set[str]:
    return {result.metric for result in results if not result.passed}


# --- metric scorers ----------------------------------------------------------
def test_claim_has_evidence() -> None:
    assert claim_has_evidence({"claims": [_claim()]}) is True
    assert claim_has_evidence({"claims": [_claim(evidence_ids=[])]}) is False
    assert claim_has_evidence({"claims": []}) is False


def test_claim_evidence_exists_rejects_dangling_ids() -> None:
    run = {"claims": [_claim()], "evidence_ids": ["ev-1"]}
    assert claim_evidence_exists(run) is True
    assert claim_evidence_exists({**run, "evidence_ids": ["ev-2"]}) is False
    assert claim_evidence_exists({"claims": [], "evidence_ids": ["ev-1"]}) is False


def test_claim_evidence_exists_checks_debate_transcripts() -> None:
    turn = {"claims": [_claim(evidence_ids=["invented"])]}
    run = {"claims": [_claim()], "evidence_ids": ["ev-1"], "debate_transcripts": [turn]}
    assert claim_evidence_exists(run) is False


def test_stance_present() -> None:
    assert stance_present({"claims": [_claim(stance="bullish")]}) is True
    assert stance_present({"claims": [_claim(stance="unknown")]}) is False


def test_conviction_in_range() -> None:
    assert conviction_in_range({"final_decision": {"conviction": 0.5}}) is True
    assert conviction_in_range({"final_decision": {"conviction": 1.5}}) is False
    assert conviction_in_range({"final_decision": {}}) is False


def test_decision_has_dissent() -> None:
    assert decision_has_dissent({"final_decision": {"dissent_summary": "bear case"}}) is True
    assert decision_has_dissent({"final_decision": {"dissent_summary": "   "}}) is False


def test_node_order_matches() -> None:
    assert node_order_matches({"node_order": list(EXPECTED_NODE_ORDER)}) is True
    dropped = [node for node in EXPECTED_NODE_ORDER if node != "bear_researcher"]
    assert node_order_matches({"node_order": dropped}) is False


def test_stub_labeled_rejects_unlabeled_output() -> None:
    run = {"claims": [_claim()], "final_decision": {"stub": True}, "stub_mode": True}
    assert stub_labeled(run) is True
    assert stub_labeled({**run, "stub_mode": False}) is False
    assert stub_labeled({**run, "final_decision": {"stub": False}}) is False
    assert stub_labeled({**run, "claims": [_claim(stub=False)]}) is False


def test_score_fixture_unknown_metric() -> None:
    fixture = {"metrics": ["not_a_real_metric"], "output": {"claims": []}}
    results = score_fixture(fixture, fixture_id="bad_metric")
    assert len(results) == 1
    assert results[0].passed is False
    assert "unknown metric" in results[0].message


# --- the gate ----------------------------------------------------------------
def test_gate_passes_on_the_real_panel() -> None:
    assert len(discover_fixtures(_GOLDEN_DIR)) >= 1
    report = run_eval_suite(_GOLDEN_DIR)
    assert report.ok is True, [r for r in report.results if not r.passed]
    assert report.total >= 100


def test_golden_panel_is_multi_ticker_with_a_floor() -> None:
    panel = json.loads((_GOLDEN_DIR / "stub_graph_panel.json").read_text(encoding="utf-8"))
    assert panel["min_decision_accuracy_5d"] > 0
    assert len({case["ticker"] for case in panel["cases"]}) >= 10
    assert all(len(case["prices"]) >= 6 for case in panel["cases"])


def test_panel_fails_below_the_accuracy_floor() -> None:
    results = score_panel(_panel(min_decision_accuracy_5d=1.01), fixture_id="p")
    assert _failed(results) == {"decision_accuracy_5d"}


def test_panel_fails_when_the_floor_is_missing() -> None:
    fixture = _panel()
    del fixture["min_decision_accuracy_5d"]
    assert _failed(score_panel(fixture, fixture_id="p")) == {"decision_accuracy_5d"}


def test_panel_fails_on_undecidable_cases() -> None:
    cases = [{"ticker": "AAPL", "prices": [100.0]}, {"ticker": "JPM", "prices": _UP}]
    assert "backtest_decidable" in _failed(score_panel(_panel(cases=cases), fixture_id="p"))


def test_panel_without_cases_fails_rather_than_skips() -> None:
    results = score_panel({"metrics": []}, fixture_id="p")
    assert [(r.metric, r.passed) for r in results] == [("fixture", False)]


def _invent_analyst_citations(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the stub LLM cite an id outside the run's evidence, as a live model can."""
    real = llm_gateway._deterministic_structured

    def inventing(schema: type[Any], context: dict[str, Any]) -> Any:
        output = real(schema, context)
        if schema is AnalystNodeOutput:
            for claim in output.claims:
                claim.evidence_ids = ["invented-id"]
        return output

    monkeypatch.setattr(llm_gateway, "_deterministic_structured", inventing)


def test_invented_citations_are_sanitized_in_the_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    _invent_analyst_citations(monkeypatch)
    assert "claim_evidence_exists" not in _failed(score_panel(_panel(), fixture_id="p"))


def test_gate_catches_citations_when_sanitizing_is_removed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _invent_analyst_citations(monkeypatch)
    monkeypatch.setattr(analysts, "sanitize_claim_evidence", lambda _s, drafts, _f, **_k: drafts)
    assert "claim_evidence_exists" in _failed(score_panel(_panel(), fixture_id="p"))


# --- staying offline ---------------------------------------------------------
def test_stub_panel_forces_stub_mode_and_restores_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")

    outputs = run_stub_panel([{"ticker": "AAPL", "prices": _UP}], trade_date="2026-06-01")

    assert outputs[0]["stub_mode"] is True
    assert "QUORUM_LLM_STUB" not in os.environ
    assert os.environ["QUORUM_INGESTION_STUB"] == "0"


def test_stub_panel_bypasses_the_redis_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("the eval gate must not touch Redis")

    monkeypatch.setattr(adapter_module, "get_redis", fail)
    monkeypatch.setattr(adapter_module, "_default_adapter", None)
    original = adapter_module.MarketDataAdapter._cached
    seen: list[Any] = []

    async def spying(self: Any, *args: Any, **kwargs: Any) -> Any:
        seen.append(self._redis_cache())
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(adapter_module.MarketDataAdapter, "_cached", spying)
    run_stub_panel([{"ticker": "AAPL", "prices": _UP}], trade_date="2026-06-01")

    assert seen and all(cache is None for cache in seen)
    assert adapter_module._default_adapter is None
