"""p_outperform: validation, flags, PM node output, stub labeling, eval metric."""

from __future__ import annotations

import pytest
from quorum.agents.nodes.portfolio_manager import portfolio_manager_node
from quorum.agents.schemas import PortfolioManagerOutput
from quorum.domain.rating import (
    FLAG_CLAMPED,
    FLAG_INCONSISTENT,
    FLAG_INVALID,
    FLAG_MISSING,
    FLAG_STUB,
    normalize_p_outperform,
    stub_p_outperform,
)
from quorum.evals.metrics import METRIC_REGISTRY, p_outperform_in_range

pytestmark = pytest.mark.unit


def test_valid_value_passes_unflagged() -> None:
    assert normalize_p_outperform(0.62, "buy") == (0.62, [])
    assert normalize_p_outperform("0.4", "underweight") == (0.4, [])
    assert normalize_p_outperform(0.5, "hold") == (0.5, [])


@pytest.mark.parametrize("raw", [None])
def test_missing_is_never_invented(raw: object) -> None:
    assert normalize_p_outperform(raw, "buy") == (None, [FLAG_MISSING])


@pytest.mark.parametrize("raw", ["abc", float("nan"), float("inf"), True, [0.5]])
def test_invalid_is_dropped_and_flagged(raw: object) -> None:
    assert normalize_p_outperform(raw, "hold") == (None, [FLAG_INVALID])


def test_out_of_range_is_clamped_and_flagged() -> None:
    assert normalize_p_outperform(1.2, "buy") == (0.99, [FLAG_CLAMPED])
    assert normalize_p_outperform(-0.3, "sell") == (0.01, [FLAG_CLAMPED])
    assert normalize_p_outperform(1.0, "buy")[1] == [FLAG_CLAMPED]


@pytest.mark.parametrize(
    ("rating", "p"),
    [("buy", 0.4), ("overweight", 0.49), ("sell", 0.7), ("underweight", 0.51), ("hold", 0.8)],
)
def test_rating_inconsistency_is_flagged_not_changed(rating: str, p: float) -> None:
    value, flags = normalize_p_outperform(p, rating)
    assert value == p
    assert flags == [FLAG_INCONSISTENT]


def test_stub_values_are_consistent_with_their_rating() -> None:
    for rating in ("buy", "overweight", "hold", "underweight", "sell"):
        value, flags = normalize_p_outperform(stub_p_outperform(rating), rating)
        assert flags == []
        assert value is not None


def test_schema_accepts_missing_forecast() -> None:
    output = PortfolioManagerOutput.model_validate(
        {
            "rating": "hold",
            "executive_summary": "s",
            "investment_thesis": "t",
            "conviction": 0.5,
        }
    )
    assert output.p_outperform is None


@pytest.mark.usefixtures("analysis_stub_env")
def test_stub_pm_node_emits_labeled_deterministic_forecast() -> None:
    state = {"ticker": "AAPL", "trade_date": "2026-06-01"}
    first = portfolio_manager_node(dict(state))["final_decision"]
    second = portfolio_manager_node(dict(state))["final_decision"]
    assert first.stub is True
    assert first.p_outperform == second.p_outperform
    assert first.p_outperform is not None
    assert 0.0 <= first.p_outperform <= 1.0
    assert FLAG_STUB in first.p_outperform_flags
    assert FLAG_INCONSISTENT not in first.p_outperform_flags


@pytest.mark.usefixtures("analysis_stub_env")
def test_stub_run_is_excludable_by_flag_and_mode() -> None:
    final = portfolio_manager_node({"ticker": "MSFT"})
    assert final["stub_mode"] is True
    assert FLAG_STUB in final["final_decision"].p_outperform_flags


def test_eval_metric_requires_present_in_range_and_labeled_stub() -> None:
    ok = {"final_decision": {"p_outperform": 0.58, "p_outperform_flags": ["stub"]}}
    assert p_outperform_in_range({**ok, "stub_mode": True}) is True
    assert p_outperform_in_range({"final_decision": {"p_outperform": 0.58}}) is True
    assert (
        p_outperform_in_range({"stub_mode": True, "final_decision": {"p_outperform": 0.5}}) is False
    )
    assert p_outperform_in_range({"final_decision": {"p_outperform": None}}) is False
    assert p_outperform_in_range({"final_decision": {"p_outperform": 1.5}}) is False
    assert p_outperform_in_range({"final_decision": {}}) is False
    assert p_outperform_in_range({}) is False
    assert "p_outperform_in_range" in METRIC_REGISTRY


def test_eval_suite_still_passes_with_p_outperform_metric(
    analysis_stub_env: None,
) -> None:
    from quorum.evals.harness import run_eval_suite

    report = run_eval_suite()
    assert report.ok
    assert any(r.metric == "p_outperform_in_range" for r in report.results)
