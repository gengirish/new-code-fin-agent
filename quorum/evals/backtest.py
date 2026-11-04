"""CI backtest harness — compare stub decision actions vs forward returns.

Ported (pattern only) from ``financial-data-ingestion/orchestration/backtesting.py``.
All yfinance/network/LLM/database coupling is stripped: forward returns are read
off a *fixed in-memory price series* supplied by the caller (a golden fixture or
the stub graph output). This module MUST run in CI with no network and no live
LLM. It is eval-only — NOT a customer-facing API and NOT a robo-advisor.

The ``decision_accuracy_5d`` metric is exposed two ways:

* :func:`decision_accuracy_5d` — a rate over many backtest cases (0.0–1.0), for
  direct use and reporting.
* :data:`BACKTEST_METRIC_REGISTRY` — a per-fixture boolean scorer with the same
  ``(output: dict) -> bool`` shape as ``quorum.evals.metrics``, so the existing
  harness can score one backtest fixture at a time additively.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from quorum.domain.rating import RATINGS_5_TIER, rating_to_action

# |5d return| (percent) below this counts as a correct HOLD.
HOLD_BAND_PCT = 3.0

_KNOWN_RATINGS = frozenset(rating.lower() for rating in RATINGS_5_TIER)


def _forward_returns(
    prices: Sequence[float] | None,
    trade_index: int = 0,
) -> dict[str, float | None]:
    """Percent forward returns (1d/5d/20d) from ``prices[trade_index]``.

    Fail-soft: any horizon that runs off the end of the series, and every
    horizon for empty/degenerate input, yields ``None`` instead of raising.
    """
    horizons = {"1d": 1, "5d": 5, "20d": 20}
    empty: dict[str, float | None] = {label: None for label in horizons}

    values = list(prices) if prices is not None else []
    n = len(values)
    if n == 0 or trade_index < 0 or trade_index >= n:
        return empty

    try:
        base = float(values[trade_index])
    except (TypeError, ValueError):
        return empty
    if base == 0.0:
        return empty

    out: dict[str, float | None] = {}
    for label, offset in horizons.items():
        idx = trade_index + offset
        if 0 <= idx < n:
            try:
                out[label] = round((float(values[idx]) - base) / base * 100.0, 4)
            except (TypeError, ValueError):
                out[label] = None
        else:
            out[label] = None
    return out


def _action_was_correct(
    action: str | None,
    forward_return: float | None,
    *,
    hold_band: float = HOLD_BAND_PCT,
) -> bool | None:
    """Was the recommended action correct given the (percent) forward return?

    BUY correct iff return > 0, SELL correct iff return < 0, HOLD correct iff
    ``|return| < hold_band``. Returns ``None`` when the return is missing or the
    action is empty/unrecognized (undecidable, not "wrong").
    """
    if forward_return is None or not action:
        return None
    normalized = str(action).upper().strip()
    if normalized == "BUY":
        return forward_return > 0
    if normalized == "SELL":
        return forward_return < 0
    if normalized == "HOLD":
        return abs(forward_return) < hold_band
    return None


def _action_from_output(output: dict[str, Any]) -> str | None:
    """Extract a BUY/SELL/HOLD action from a stub run/fixture output.

    Accepts an explicit ``action`` key, or a ``final_decision.rating`` (as
    produced by the portfolio manager / stub graph). Returns ``None`` when no
    recognizable action is present.
    """
    explicit = output.get("action")
    if explicit:
        normalized = str(explicit).upper().strip()
        return normalized if normalized in {"BUY", "SELL", "HOLD"} else None

    decision = output.get("final_decision")
    if isinstance(decision, dict):
        rating = str(decision.get("rating") or "").lower().strip()
        # rating_to_action maps anything unrecognised to hold, which would score a
        # garbage rating as a real decision here rather than as undecidable.
        if rating in _KNOWN_RATINGS:
            return rating_to_action(rating).upper()
    return None


def run_single_backtest(
    prices: Sequence[float] | None,
    action: str | None,
    *,
    trade_index: int = 0,
    ticker: str | None = None,
    hold_band: float = HOLD_BAND_PCT,
) -> dict[str, Any]:
    """Compare one decision action against forward returns on a fixed series.

    This is the network-free analogue of the salvaged ``run_single_backtest``:
    the caller supplies the stub decision ``action`` and the historical
    ``prices`` window; no graph propagation or price download happens here.
    """
    returns = _forward_returns(prices, trade_index)
    normalized = str(action).upper().strip() if action else None
    correct = _action_was_correct(normalized, returns.get("5d"), hold_band=hold_band)
    return {
        "ticker": ticker,
        "trade_index": trade_index,
        "predicted_action": normalized,
        "forward_return_1d": returns["1d"],
        "forward_return_5d": returns["5d"],
        "forward_return_20d": returns["20d"],
        "was_correct": correct,
        "status": "completed",
    }


def backtest_from_output(
    output: dict[str, Any],
    *,
    hold_band: float = HOLD_BAND_PCT,
) -> dict[str, Any]:
    """Run a single backtest from a fixture/stub ``output`` dict.

    Expects ``prices`` (list of floats), an action source (``action`` or
    ``final_decision.rating``), and optional ``trade_index``/``ticker``.
    """
    action = _action_from_output(output)
    return run_single_backtest(
        output.get("prices"),
        action,
        trade_index=int(output.get("trade_index", 0) or 0),
        ticker=output.get("ticker"),
        hold_band=hold_band,
    )


def decision_accuracy_5d(
    cases: Sequence[dict[str, Any]],
    *,
    hold_band: float = HOLD_BAND_PCT,
) -> float:
    """Fraction of backtest cases whose action matched the 5d forward return.

    Each case is an output dict (see :func:`backtest_from_output`). Undecidable
    cases (``was_correct is None``) are excluded from the denominator. Returns
    ``0.0`` when there are no decidable cases.
    """
    decided = 0
    correct = 0
    for case in cases:
        result = backtest_from_output(case, hold_band=hold_band)
        outcome = result["was_correct"]
        if outcome is None:
            continue
        decided += 1
        if outcome:
            correct += 1
    if decided == 0:
        return 0.0
    return round(correct / decided, 8)


def decision_accuracy_5d_metric(output: dict[str, Any]) -> bool:
    """Harness-compatible boolean scorer for a single backtest fixture.

    Passes iff the decision action was correct on the 5d forward return.
    An undecidable case (missing return / no action) scores ``False`` so the
    fixture surfaces as a failure rather than silently passing.
    """
    return backtest_from_output(output)["was_correct"] is True


# Same shape as quorum.evals.metrics.METRIC_REGISTRY; merged in additively by
# the harness so existing metrics stay untouched.
BACKTEST_METRIC_REGISTRY: dict[str, Any] = {
    "decision_accuracy_5d": decision_accuracy_5d_metric,
}
