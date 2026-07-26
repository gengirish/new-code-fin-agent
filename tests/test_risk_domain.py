"""Deterministic checks for pure risk metrics in quorum.domain.risk.

Values are asserted within tolerance against hand-computed or independently
re-derived numbers on a fixed price/return fixture.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from quorum.domain.risk import (
    DEFAULT_RISK_FREE_RATE,
    TRADING_DAYS,
    calculate_beta,
    calculate_maximum_drawdown,
    calculate_sharpe_ratio,
    calculate_sortino_ratio,
    calculate_var,
    comprehensive_risk_analysis,
)

# Fixed deterministic price series (peak 120 at idx 3, trough 90 at idx 4).
PRICES = [100.0, 110.0, 105.0, 120.0, 90.0, 95.0, 130.0]

# Simple period-over-period returns for PRICES.
RETURNS = list(np.diff(PRICES) / np.asarray(PRICES[:-1]))

TOL = 1e-6


def test_returns_fixture_is_stable() -> None:
    assert len(RETURNS) == len(PRICES) - 1
    assert RETURNS[0] == pytest.approx(0.10, abs=TOL)
    assert RETURNS[3] == pytest.approx(-0.25, abs=TOL)


def test_maximum_drawdown_known_values() -> None:
    result = calculate_maximum_drawdown(PRICES)
    # Peak 120 (idx 3) to trough 90 (idx 4): (90-120)/120 = -0.25.
    assert result["max_drawdown"] == pytest.approx(-0.25, abs=TOL)
    assert result["max_drawdown_index"] == 4
    assert result["drawdown_duration"] == 1


def test_var_historical_percentile() -> None:
    result = calculate_var(RETURNS, confidence_level=0.95, method="historical")
    expected = float(np.percentile(RETURNS, 5.0))
    assert result["var"] == pytest.approx(expected, abs=TOL)
    assert result["observations"] == len(RETURNS)
    # Losses are represented as negative returns.
    assert result["var"] <= 0.0
    # Expected shortfall is no better (>= in loss terms) than VaR.
    assert result["expected_shortfall"] <= result["var"] + TOL


def test_var_parametric_matches_normal_quantile() -> None:
    result = calculate_var(RETURNS, confidence_level=0.99, method="parametric")
    arr = np.asarray(RETURNS)
    # z_0.01 ~= -2.326348 for the standard normal.
    expected = float(arr.mean()) + (-2.326348) * float(arr.std())
    assert result["var"] == pytest.approx(expected, abs=1e-4)


def test_sharpe_ratio_matches_formula() -> None:
    result = calculate_sharpe_ratio(RETURNS)
    excess = np.asarray(RETURNS) - DEFAULT_RISK_FREE_RATE / TRADING_DAYS
    expected = float(excess.mean()) / float(excess.std()) * math.sqrt(TRADING_DAYS)
    assert result == pytest.approx(expected, abs=1e-4)


def test_sortino_ratio_matches_formula() -> None:
    result = calculate_sortino_ratio(RETURNS)
    excess = np.asarray(RETURNS) - DEFAULT_RISK_FREE_RATE / TRADING_DAYS
    downside = excess[excess < 0]
    expected = float(excess.mean()) / float(downside.std()) * math.sqrt(TRADING_DAYS)
    assert result == pytest.approx(expected, abs=1e-4)


def test_sortino_zero_downside_returns_zero_not_inf() -> None:
    # Strictly increasing returns => no negative excess => no inf.
    monotonic = [0.05, 0.06, 0.07, 0.08]
    assert calculate_sortino_ratio(monotonic) == 0.0


def test_beta_perfectly_correlated_double() -> None:
    market = [0.01, -0.02, 0.03, -0.01, 0.02]
    asset = [2.0 * m for m in market]
    result = calculate_beta(asset, market)
    assert result["beta"] == pytest.approx(2.0, abs=1e-6)
    assert result["r_squared"] == pytest.approx(1.0, abs=1e-6)


def test_beta_zero_market_variance_is_none() -> None:
    result = calculate_beta([0.01, 0.02, 0.03], [0.0, 0.0, 0.0])
    assert result == {"beta": None, "alpha": None, "r_squared": None}


def test_comprehensive_risk_analysis_is_json_safe() -> None:
    market_prices = [100.0, 101.0, 99.0, 102.0, 97.0, 98.0, 105.0]
    report = comprehensive_risk_analysis(PRICES, market_prices)
    assert report["observations"] == len(PRICES)
    assert report["maximum_drawdown"]["max_drawdown"] == pytest.approx(-0.25, abs=TOL)
    assert report["beta"]["beta"] is not None
    assert isinstance(report["sharpe_ratio"], float)
    # No inf/nan leaks that would break json.dumps downstream.
    import json

    json.dumps(report)


@pytest.mark.parametrize(
    "fn",
    [calculate_sharpe_ratio, calculate_sortino_ratio],
)
def test_ratios_none_on_empty(fn) -> None:
    assert fn([]) is None
    assert fn(None) is None


def test_var_empty_series_is_soft() -> None:
    result = calculate_var([])
    assert result["var"] is None
    assert result["observations"] == 0


def test_maximum_drawdown_short_series_is_soft() -> None:
    result = calculate_maximum_drawdown([100.0])
    assert result["max_drawdown"] is None
    assert result["drawdown_duration"] is None
