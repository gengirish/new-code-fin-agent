"""Outcome scoring — the rule that turns a decision's measured returns into a result.

Pure domain logic, no I/O. One place decides CORRECT / MISS / UNSCORED so the
flywheel writer, calibration stats, the journal API and lesson text agree.

Rule (alpha = realized - benchmark, both finite):
  buy / overweight     CORRECT when alpha > 0
  sell / underweight   CORRECT when alpha < 0
  hold (and any other) CORRECT when |alpha| <= HOLD_ALPHA_THRESHOLD
  otherwise            MISS

UNSCORED (excluded from every hit-rate numerator and denominator):
  - realized or benchmark return missing, NaN or infinite
  - returns came from deterministic stub data, not price_series
"""

from __future__ import annotations

import math
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

HOLD_ALPHA_THRESHOLD = 0.02

# Measurement windows in duration order; also the display order everywhere.
HORIZON_ORDER: tuple[str, ...] = ("1w", "1m", "3m")

STUB_RETURNS_SOURCE = "stub"


class OutcomeResult(StrEnum):
    CORRECT = "correct"
    MISS = "miss"
    UNSCORED = "unscored"


class UnscoredReason(StrEnum):
    NO_BENCHMARK_DATA = "no_benchmark_data"
    NO_RETURN_DATA = "no_return_data"
    STUB_DATA = "stub_data"


def is_finite(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


def finite_or_none(value: float | None) -> float | None:
    return value if is_finite(value) else None


def horizon_sort_key(horizon: str) -> tuple[int, str]:
    """Duration order (1w < 1m < 3m); unknown horizons last, alphabetically."""
    try:
        return (HORIZON_ORDER.index(horizon), horizon)
    except ValueError:
        return (len(HORIZON_ORDER), horizon)


def unscored_reason(
    realized: float | None,
    benchmark: float | None,
    returns_source: str | None,
) -> UnscoredReason | None:
    """Why an outcome cannot be scored, or None when it can."""
    if returns_source == STUB_RETURNS_SOURCE:
        return UnscoredReason.STUB_DATA
    if not is_finite(benchmark):
        return UnscoredReason.NO_BENCHMARK_DATA
    if not is_finite(realized):
        return UnscoredReason.NO_RETURN_DATA
    return None


def score_outcome(
    action: str,
    realized: float | None,
    benchmark: float | None,
) -> OutcomeResult:
    """Apply the scoring rule. Non-finite inputs are UNSCORED, never a MISS."""
    if not (is_finite(realized) and is_finite(benchmark)):
        return OutcomeResult.UNSCORED
    alpha = realized - benchmark  # type: ignore[operator]
    normalized = action.strip().lower()
    if normalized in {"buy", "overweight"}:
        correct = alpha > 0
    elif normalized in {"sell", "underweight"}:
        correct = alpha < 0
    else:
        correct = abs(alpha) <= HOLD_ALPHA_THRESHOLD
    return OutcomeResult.CORRECT if correct else OutcomeResult.MISS


def stored_result(
    *,
    realized: float | None,
    benchmark: float | None,
    returns_source: str | None,
    was_correct: bool,
) -> tuple[OutcomeResult, UnscoredReason | None]:
    """Result for a persisted outcome row (rows may predate the NaN guard)."""
    reason = unscored_reason(realized, benchmark, returns_source)
    if reason is not None:
        return OutcomeResult.UNSCORED, reason
    return (OutcomeResult.CORRECT if was_correct else OutcomeResult.MISS), None


class OutcomeMeasurement(BaseModel):
    """A measurement about to be persisted. Rejects NaN/±Infinity outright."""

    model_config = ConfigDict(allow_inf_nan=False, frozen=True)

    horizon: str = Field(min_length=1)
    realized_return: float
    benchmark_return: float
    benchmark_symbol: str | None = None
    returns_source: str
    was_correct: bool
