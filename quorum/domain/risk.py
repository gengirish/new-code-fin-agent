"""Pure quantitative risk metrics for technical enrichment and CI evals.

Ported from ``financial-data-ingestion/models/risk_assessment.py`` with all
plotting/optimization/IO stripped. Functions accept plain price or return
sequences and return JSON-safe floats/dicts. Degenerate input (empty or too
short series) returns ``None``/``0.0`` sensibly instead of raising.

NOTE: numpy/pandas are the only heavy deps here. There are deliberately NO
matplotlib/seaborn/plotly imports — these functions must stay import-safe in CI.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

TRADING_DAYS = 252
DEFAULT_RISK_FREE_RATE = 0.02


def _to_array(values: Sequence[float] | None) -> np.ndarray:
    """Coerce a sequence to a 1-D float array, dropping NaN/inf entries."""
    if values is None:
        return np.empty(0, dtype=float)
    arr = np.asarray(list(values), dtype=float).ravel()
    if arr.size == 0:
        return arr
    return arr[np.isfinite(arr)]


def _returns_from_prices(prices: Sequence[float] | None) -> np.ndarray:
    """Simple period-over-period returns from a price series."""
    arr = _to_array(prices)
    if arr.size < 2:
        return np.empty(0, dtype=float)
    prev = arr[:-1]
    # Guard against divide-by-zero on flat/zero prices.
    with np.errstate(divide="ignore", invalid="ignore"):
        rets = (arr[1:] - prev) / prev
    return rets[np.isfinite(rets)]


def calculate_var(
    returns: Sequence[float] | None,
    confidence_level: float = 0.95,
    method: str = "historical",
) -> dict[str, float | int | str | None]:
    """Value at Risk plus Expected Shortfall on a return series.

    ``method`` is ``"historical"`` (empirical percentile) or ``"parametric"``
    (normal assumption). VaR is returned as a signed return (losses negative).
    Returns ``var=None`` when there are too few observations.
    """
    arr = _to_array(returns)
    result: dict[str, float | int | str | None] = {
        "var": None,
        "expected_shortfall": None,
        "confidence_level": float(confidence_level),
        "method": method,
        "observations": int(arr.size),
    }
    if arr.size == 0:
        return result

    alpha = 1.0 - confidence_level
    if method == "parametric":
        # Normal-distribution quantile without pulling in scipy.
        mean = float(arr.mean())
        std = float(arr.std())
        var_value = mean + _norm_ppf(alpha) * std
    else:
        var_value = float(np.percentile(arr, alpha * 100.0))

    below = arr[arr <= var_value]
    expected_shortfall = float(below.mean()) if below.size > 0 else var_value

    result["var"] = round(var_value, 8)
    result["expected_shortfall"] = round(expected_shortfall, 8)
    return result


def _norm_ppf(p: float) -> float:
    """Inverse standard-normal CDF (Acklam's rational approximation).

    Avoids a scipy dependency. Accurate to ~1e-9 over the open interval.
    """
    if p <= 0.0:
        return float("-inf")
    if p >= 1.0:
        return float("inf")

    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    ]
    p_low = 0.02425
    p_high = 1.0 - p_low
    if p < p_low:
        q = np.sqrt(-2.0 * np.log(p))
        return float(
            (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
            / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return float(
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    q = np.sqrt(-2.0 * np.log(1.0 - p))
    return float(
        -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
        / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    )


def calculate_sharpe_ratio(
    returns: Sequence[float] | None,
    risk_free_rate: float = DEFAULT_RISK_FREE_RATE,
    periods_per_year: int = TRADING_DAYS,
) -> float | None:
    """Annualized Sharpe ratio from a periodic return series.

    ``risk_free_rate`` is an annual rate; it is converted to per-period.
    Returns ``None`` for empty input or ``0.0`` when volatility is zero.
    """
    arr = _to_array(returns)
    if arr.size == 0:
        return None
    excess = arr - risk_free_rate / periods_per_year
    std = float(excess.std())
    if std == 0.0:
        return 0.0
    return round(float(excess.mean()) / std * np.sqrt(periods_per_year), 8)


def calculate_sortino_ratio(
    returns: Sequence[float] | None,
    risk_free_rate: float = DEFAULT_RISK_FREE_RATE,
    periods_per_year: int = TRADING_DAYS,
) -> float | None:
    """Annualized Sortino ratio (downside-deviation risk-adjusted return).

    Returns ``None`` for empty input and ``0.0`` when there is no downside
    deviation (no negative excess returns) — avoiding a non-JSON-safe ``inf``.
    """
    arr = _to_array(returns)
    if arr.size == 0:
        return None
    excess = arr - risk_free_rate / periods_per_year
    downside = excess[excess < 0]
    if downside.size == 0:
        return 0.0
    downside_deviation = float(downside.std())
    if downside_deviation == 0.0:
        return 0.0
    return round(float(excess.mean()) / downside_deviation * np.sqrt(periods_per_year), 8)


def calculate_beta(
    asset_returns: Sequence[float] | None,
    market_returns: Sequence[float] | None,
    periods_per_year: int = TRADING_DAYS,
) -> dict[str, float | None]:
    """Beta, annualized alpha, and R-squared of an asset vs a market series.

    Series are aligned on their common leading length. Returns ``None`` metrics
    when there is insufficient overlap or the market has zero variance.
    """
    asset = _to_array(asset_returns)
    market = _to_array(market_returns)
    n = min(asset.size, market.size)
    empty: dict[str, float | None] = {"beta": None, "alpha": None, "r_squared": None}
    if n < 2:
        return empty
    asset = asset[:n]
    market = market[:n]

    # Use a single covariance matrix so covariance and market variance share
    # the same ddof (the salvaged source mixed ddof=1 cov with ddof=0 var).
    cov_matrix = np.cov(asset, market)
    market_variance = float(cov_matrix[1, 1])
    if market_variance == 0.0:
        return empty

    covariance = float(cov_matrix[0, 1])
    beta = covariance / market_variance
    alpha = float(asset.mean()) - beta * float(market.mean())

    denom = float(asset.std()) * float(market.std())
    r_squared = 0.0 if denom == 0.0 else float(np.corrcoef(asset, market)[0, 1]) ** 2

    return {
        "beta": round(beta, 8),
        "alpha": round(alpha * periods_per_year, 8),
        "r_squared": round(r_squared, 8),
    }


def calculate_maximum_drawdown(
    prices: Sequence[float] | None,
) -> dict[str, float | int | None]:
    """Maximum drawdown of a price series as a signed fraction (losses negative).

    Also returns the index where the trough occurs and the peak-to-trough
    duration in periods. Returns ``None`` metrics for series shorter than two.
    """
    arr = _to_array(prices)
    result: dict[str, float | int | None] = {
        "max_drawdown": None,
        "max_drawdown_index": None,
        "drawdown_duration": None,
    }
    if arr.size < 2:
        return result

    running_max = np.maximum.accumulate(arr)
    with np.errstate(divide="ignore", invalid="ignore"):
        drawdown = (arr - running_max) / running_max
    drawdown = np.where(np.isfinite(drawdown), drawdown, 0.0)

    trough_idx = int(np.argmin(drawdown))
    max_dd = float(drawdown[trough_idx])
    # Peak index preceding the trough = last index at/above running max.
    peak_idx = int(np.argmax(arr[: trough_idx + 1]))

    result["max_drawdown"] = round(max_dd, 8)
    result["max_drawdown_index"] = trough_idx
    result["drawdown_duration"] = trough_idx - peak_idx
    return result


def comprehensive_risk_analysis(
    prices: Sequence[float] | None,
    market_prices: Sequence[float] | None = None,
    *,
    risk_free_rate: float = DEFAULT_RISK_FREE_RATE,
    confidence_level: float = 0.95,
) -> dict[str, object]:
    """Bundle the individual risk metrics into one JSON-safe report.

    Given a price series (and optionally a market price series for beta),
    computes returns internally and aggregates VaR, Sharpe, Sortino, beta,
    and maximum drawdown. Always returns a dict; degenerate inputs yield
    ``None`` sub-metrics rather than raising.
    """
    returns = _returns_from_prices(prices)
    observations = int(_to_array(prices).size)

    report: dict[str, object] = {
        "observations": observations,
        "var": calculate_var(returns, confidence_level=confidence_level),
        "sharpe_ratio": calculate_sharpe_ratio(returns, risk_free_rate=risk_free_rate),
        "sortino_ratio": calculate_sortino_ratio(returns, risk_free_rate=risk_free_rate),
        "maximum_drawdown": calculate_maximum_drawdown(prices),
        "beta": {"beta": None, "alpha": None, "r_squared": None},
    }
    if market_prices is not None:
        market_returns = _returns_from_prices(market_prices)
        report["beta"] = calculate_beta(returns, market_returns)
    return report
