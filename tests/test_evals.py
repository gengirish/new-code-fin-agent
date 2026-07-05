"""Unit tests for eval metric scorers and harness."""

from __future__ import annotations

import json
from pathlib import Path

from quorum.evals.harness import discover_fixtures, run_eval_suite, score_fixture
from quorum.evals.metrics import (
    claim_has_evidence,
    conviction_in_range,
    decision_has_dissent,
    stance_present,
)

_GOLDEN_DIR = Path(__file__).resolve().parents[1] / "quorum" / "evals" / "golden"


def _load_golden(name: str) -> dict:
    path = _GOLDEN_DIR / name
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def test_golden_fixtures_discovered() -> None:
    fixtures = discover_fixtures(_GOLDEN_DIR)
    assert len(fixtures) >= 3


def test_run_eval_suite_passes_on_golden_fixtures() -> None:
    report = run_eval_suite(_GOLDEN_DIR)
    assert report.total >= 8
    assert report.ok is True
    assert report.failed == 0


def test_claim_has_evidence_passes_on_analyst_fixture() -> None:
    fixture = _load_golden("aapl_stub_analyst_claims.json")
    assert claim_has_evidence(fixture["output"]) is True


def test_claim_has_evidence_fails_without_evidence_ids() -> None:
    run = {"claims": [{"text": "no refs", "stance": "neutral", "evidence_ids": []}]}
    assert claim_has_evidence(run) is False


def test_stance_present_passes_on_debate_fixture() -> None:
    fixture = _load_golden("aapl_stub_debate_claims.json")
    assert stance_present(fixture["output"]) is True


def test_stance_present_fails_on_invalid_stance() -> None:
    run = {
        "claims": [
            {
                "text": "bad stance",
                "stance": "unknown",
                "evidence_ids": ["ev-1"],
            }
        ]
    }
    assert stance_present(run) is False


def test_conviction_in_range_passes_on_final_decision_fixture() -> None:
    fixture = _load_golden("aapl_stub_final_decision.json")
    assert conviction_in_range(fixture["output"]) is True


def test_conviction_in_range_fails_out_of_bounds() -> None:
    run = {"final_decision": {"conviction": 1.5, "dissent_summary": "x"}}
    assert conviction_in_range(run) is False


def test_decision_has_dissent_passes_on_final_decision_fixture() -> None:
    fixture = _load_golden("aapl_stub_final_decision.json")
    assert decision_has_dissent(fixture["output"]) is True


def test_decision_has_dissent_fails_when_empty() -> None:
    run = {"final_decision": {"conviction": 0.5, "dissent_summary": "   "}}
    assert decision_has_dissent(run) is False


def test_score_fixture_unknown_metric() -> None:
    fixture = {
        "eval_id": "bad_metric",
        "metrics": ["not_a_real_metric"],
        "output": {"claims": []},
    }
    results = score_fixture(fixture, fixture_id="bad_metric")
    assert len(results) == 1
    assert results[0].passed is False
    assert "unknown metric" in results[0].message
