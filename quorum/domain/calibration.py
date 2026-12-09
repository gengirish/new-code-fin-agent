"""Calibration and scoring math for probabilistic forecasts.

Pure, stdlib-only functions shared by every place a Quorum number is computed: the
Phase III experiment harness (``scripts/phase3_harness/scoring.py``) and the forward
track-record aggregate (``quorum/services/track_record_scoring.py``). One code path
means a figure in a report and a figure on a website cannot disagree.

A *scored* forecast is a ``(p, y)`` pair: ``p`` the forecast probability that an event
happens, ``y`` 1.0 if it did and 0.0 if it did not.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable, Sequence
from typing import Any

Scored = tuple[float, float]

# Probabilities are clipped to [eps, 1 - eps] inside log loss so a confident miss costs a
# large but finite amount. Pre-registered in docs/TRACK_RECORD.md; do not change silently.
LOG_LOSS_EPS = 1e-6

# Coarse bins used by the Phase III report (conviction rarely leaves 0.3-0.8).
CALIBRATION_BINS: list[tuple[float, float]] = [
    (0.0, 0.4),
    (0.4, 0.5),
    (0.5, 0.6),
    (0.6, 0.7),
    (0.7, 1.01),
]

# Ten equal-width bins for probability forecasts over the full [0, 1] range. Used by the
# forward track record. The top bin's upper edge is 1.01 so p == 1.0 is included.
DECILE_BINS: list[tuple[float, float]] = [(i / 10, (i + 1) / 10) for i in range(9)] + [(0.9, 1.01)]

DEFAULT_BOOTSTRAP_RESAMPLES = 2000
DEFAULT_BOOTSTRAP_SEED = 20260101


def brier_score(scored: Sequence[Scored]) -> float | None:
    """Mean squared error between forecast probability and outcome; lower is better."""
    if not scored:
        return None
    return statistics.fmean((p - y) ** 2 for p, y in scored)


def log_loss(scored: Sequence[Scored], eps: float = LOG_LOSS_EPS) -> float | None:
    """Mean negative log-likelihood of the outcomes; lower is better."""
    if not scored:
        return None
    total = 0.0
    for p, y in scored:
        clipped = min(max(p, eps), 1.0 - eps)
        total += -(y * math.log(clipped) + (1.0 - y) * math.log(1.0 - clipped))
    return total / len(scored)


def threshold_accuracy(scored: Sequence[Scored], threshold: float = 0.5) -> float | None:
    """Share of forecasts whose side of ``threshold`` matches the outcome.

    ``p >= threshold`` predicts the event. Forecasts exactly at the threshold are counted
    as predicting the event, so ``always-0.5`` is "always predict outperform".
    """
    if not scored:
        return None
    hits = sum(1 for p, y in scored if (p >= threshold) == (y >= 0.5))
    return hits / len(scored)


def expected_calibration_error(
    scored: Sequence[Scored],
    bins: Sequence[tuple[float, float]] = CALIBRATION_BINS,
) -> float:
    """Count-weighted mean of |mean forecast - observed frequency| across bins."""
    total = len(scored)
    error = 0.0
    for lower, upper in bins:
        bucket = [(p, y) for p, y in scored if lower <= p < upper]
        if not bucket:
            continue
        mean_p = statistics.fmean(p for p, _ in bucket)
        mean_y = statistics.fmean(y for _, y in bucket)
        error += (len(bucket) / total) * abs(mean_p - mean_y)
    return error


def reliability_bins(
    scored: Sequence[Scored],
    bins: Sequence[tuple[float, float]] = CALIBRATION_BINS,
) -> list[dict[str, Any]]:
    """Per-bin count, mean forecast, observed frequency and gap (forecast - observed)."""
    out: list[dict[str, Any]] = []
    for lower, upper in bins:
        bucket = [(p, y) for p, y in scored if lower <= p < upper]
        row: dict[str, Any] = {
            "lower": lower,
            "upper": min(upper, 1.0),
            "count": len(bucket),
            "mean_forecast": None,
            "observed": None,
            "gap": None,
        }
        if bucket:
            mean_p = statistics.fmean(p for p, _ in bucket)
            mean_y = statistics.fmean(y for _, y in bucket)
            row.update(mean_forecast=mean_p, observed=mean_y, gap=mean_p - mean_y)
        out.append(row)
    return out


def bootstrap_ci[T](
    items: Sequence[T],
    statistic: Callable[[Sequence[T]], float | None],
    *,
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    confidence: float = 0.95,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval for ``statistic`` over ``items``.

    Resamples cases with replacement, deterministically for a given ``seed`` so a
    published interval can be reproduced exactly. Returns ``None`` for fewer than two
    items: a single case has no sampling distribution worth reporting.
    """
    n = len(items)
    if n < 2:
        return None
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(n_resamples):
        sample = [items[rng.randrange(n)] for _ in range(n)]
        value = statistic(sample)
        if value is not None:
            values.append(value)
    if not values:
        return None
    values.sort()
    tail = (1.0 - confidence) / 2.0
    lo = values[min(len(values) - 1, int(math.floor(tail * len(values))))]
    hi = values[min(len(values) - 1, int(math.ceil((1.0 - tail) * len(values))) - 1)]
    return lo, hi
