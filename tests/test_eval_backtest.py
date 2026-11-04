"""Truth-matrix and harness-wiring checks for quorum.evals.backtest.

Everything here is network-free and LLM-free: forward returns are read off a
fixed in-memory price series.
"""

from __future__ import annotations

import pytest
from quorum.evals.backtest import (
    BACKTEST_METRIC_REGISTRY,
    _action_was_correct,
    _forward_returns,
    backtest_from_output,
    decision_accuracy_5d,
    decision_accuracy_5d_metric,
    run_single_backtest,
)

POS = 5.0
NEG = -5.0
FLAT = 0.0
SMALL = 1.0  # within default HOLD band of 3.0


# --- _action_was_correct truth matrix: action x {pos, neg, flat} ------------
@pytest.mark.parametrize(
    ("action", "forward_return", "expected"),
    [
        # BUY correct iff forward_return > 0
        ("BUY", POS, True),
        ("BUY", NEG, False),
        ("BUY", FLAT, False),
        # SELL correct iff forward_return < 0
        ("SELL", POS, False),
        ("SELL", NEG, True),
        ("SELL", FLAT, False),
        # HOLD correct iff |forward_return| small (< 3.0 band)
        ("HOLD", POS, False),
        ("HOLD", NEG, False),
        ("HOLD", FLAT, True),
        ("HOLD", SMALL, True),
    ],
)
def test_action_was_correct_matrix(action, forward_return, expected) -> None:
    assert _action_was_correct(action, forward_return) is expected


def test_action_was_correct_is_case_insensitive() -> None:
    assert _action_was_correct("buy", POS) is True
    assert _action_was_correct(" Sell ", NEG) is True


def test_action_was_correct_undecidable_returns_none() -> None:
    assert _action_was_correct("BUY", None) is None
    assert _action_was_correct("", POS) is None
    assert _action_was_correct(None, POS) is None
    assert _action_was_correct("MAYBE", POS) is None


def test_hold_band_boundary_is_exclusive() -> None:
    # Exactly at the band edge is NOT "small".
    assert _action_was_correct("HOLD", 3.0) is False
    assert _action_was_correct("HOLD", 2.999) is True
    # Custom band widens tolerance.
    assert _action_was_correct("HOLD", 4.0, hold_band=5.0) is True


# --- _forward_returns on a fixed series --------------------------------------
def test_forward_returns_fixed_series() -> None:
    # base=100 at idx 0; +10% at idx 5; 20d runs off the end.
    prices = [100.0, 100.0, 100.0, 100.0, 100.0, 110.0]
    returns = _forward_returns(prices, trade_index=0)
    assert returns["1d"] == pytest.approx(0.0)
    assert returns["5d"] == pytest.approx(10.0)
    assert returns["20d"] is None


def test_forward_returns_soft_on_degenerate_input() -> None:
    assert _forward_returns([], 0) == {"1d": None, "5d": None, "20d": None}
    assert _forward_returns([100.0], 0) == {"1d": None, "5d": None, "20d": None}
    # Out-of-range index.
    assert _forward_returns([100.0, 101.0], 5) == {"1d": None, "5d": None, "20d": None}
    # Zero base price cannot yield a percentage.
    assert _forward_returns([0.0, 1.0, 2.0], 0)["1d"] is None


# --- run_single_backtest ------------------------------------------------------
def test_run_single_backtest_buy_correct() -> None:
    prices = [100.0, 100.0, 100.0, 100.0, 100.0, 110.0]
    result = run_single_backtest(prices, "buy", ticker="AAPL")
    assert result["predicted_action"] == "BUY"
    assert result["forward_return_5d"] == pytest.approx(10.0)
    assert result["was_correct"] is True
    assert result["ticker"] == "AAPL"
    assert result["status"] == "completed"


def test_run_single_backtest_sell_incorrect_on_rally() -> None:
    prices = [100.0, 100.0, 100.0, 100.0, 100.0, 110.0]
    result = run_single_backtest(prices, "sell")
    assert result["was_correct"] is False


# --- output/fixture extraction + accuracy rate -------------------------------
def test_backtest_from_output_reads_final_decision_rating() -> None:
    output = {
        "ticker": "AAPL",
        "prices": [100.0, 100.0, 100.0, 100.0, 100.0, 90.0],  # -10% at 5d
        "final_decision": {"rating": "sell"},
    }
    result = backtest_from_output(output)
    assert result["predicted_action"] == "SELL"
    assert result["was_correct"] is True


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("buy", "BUY"),
        ("overweight", "BUY"),
        ("Overweight", "BUY"),
        ("hold", "HOLD"),
        ("underweight", "SELL"),
        ("sell", "SELL"),
    ],
)
def test_backtest_from_output_maps_every_pm_rating(rating: str, expected: str) -> None:
    output = {"prices": [100.0] * 6, "final_decision": {"rating": rating}}
    assert backtest_from_output(output)["predicted_action"] == expected


def test_backtest_from_output_unknown_rating_is_undecidable_not_hold() -> None:
    output = {"prices": [100.0] * 6, "final_decision": {"rating": "moonshot"}}
    result = backtest_from_output(output)
    assert result["predicted_action"] is None
    assert result["was_correct"] is None


def test_decision_accuracy_5d_rate() -> None:
    up = [100.0, 100.0, 100.0, 100.0, 100.0, 110.0]  # +10%
    down = [100.0, 100.0, 100.0, 100.0, 100.0, 90.0]  # -10%
    cases = [
        {"prices": up, "action": "BUY"},  # correct
        {"prices": down, "action": "SELL"},  # correct
        {"prices": up, "action": "SELL"},  # incorrect
        {"prices": up, "final_decision": {"rating": "hold"}},  # incorrect (big move)
    ]
    assert decision_accuracy_5d(cases) == pytest.approx(0.5)


def test_decision_accuracy_5d_excludes_undecidable() -> None:
    cases = [
        {"prices": [100.0, 100.0, 100.0, 100.0, 100.0, 110.0], "action": "BUY"},  # correct
        {"prices": [100.0], "action": "BUY"},  # undecidable -> excluded
    ]
    assert decision_accuracy_5d(cases) == pytest.approx(1.0)


def test_decision_accuracy_5d_empty_is_zero() -> None:
    assert decision_accuracy_5d([]) == 0.0


# --- harness-compatible boolean metric wrapper -------------------------------
def test_metric_wrapper_registered_and_boolean() -> None:
    assert "decision_accuracy_5d" in BACKTEST_METRIC_REGISTRY
    good = {"prices": [100.0, 100.0, 100.0, 100.0, 100.0, 110.0], "action": "BUY"}
    bad = {"prices": [100.0, 100.0, 100.0, 100.0, 100.0, 110.0], "action": "SELL"}
    undecidable = {"prices": [100.0], "action": "BUY"}
    assert decision_accuracy_5d_metric(good) is True
    assert decision_accuracy_5d_metric(bad) is False
    # Undecidable scores False (surfaces as a failure, not a silent pass).
    assert decision_accuracy_5d_metric(undecidable) is False
