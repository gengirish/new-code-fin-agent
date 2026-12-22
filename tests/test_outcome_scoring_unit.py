"""Outcome scoring rule (D1) — table-driven, no database."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from quorum.domain.outcome_scoring import (
    HORIZON_ORDER,
    OutcomeMeasurement,
    OutcomeResult,
    UnscoredReason,
    horizon_sort_key,
    score_outcome,
    stored_result,
)

pytestmark = pytest.mark.unit

NAN = float("nan")
INF = float("inf")
C, M, U = OutcomeResult.CORRECT, OutcomeResult.MISS, OutcomeResult.UNSCORED


@pytest.mark.parametrize(
    ("action", "realized", "benchmark", "expected"),
    [
        # TATASTEEL, 1w (QA 09/12/2026)
        ("buy", 0.10, NAN, U),
        ("buy", 0.10, 0.0, C),
        # buy / overweight: alpha > 0
        ("buy", 0.12, 0.05, C),
        ("buy", 0.05, 0.05, M),  # zero alpha is not a hit
        ("buy", 0.02, 0.08, M),
        ("overweight", 0.10, 0.04, C),
        ("BUY", 0.10, 0.04, C),  # case-insensitive
        # sell / underweight: alpha < 0
        ("sell", -0.05, 0.02, C),
        ("sell", 0.10, 0.02, M),
        ("underweight", 0.01, 0.06, C),
        # hold: |alpha| <= 2% (rule kept as-is, confirmed 09/12/2026)
        ("hold", 0.03, 0.02, C),
        ("hold", 0.04, 0.02, C),  # boundary: |alpha| == 0.02
        ("hold", 0.15, 0.02, M),
        ("hold", -0.05, 0.02, M),
        # non-finite inputs are never a MISS
        ("sell", -0.05, NAN, U),
        ("hold", 0.01, NAN, U),
        ("buy", NAN, 0.01, U),
        ("buy", INF, 0.01, U),
        ("buy", 0.10, None, U),
        ("buy", None, None, U),
    ],
)
def test_scoring_rule(
    action: str, realized: float | None, benchmark: float | None, expected: OutcomeResult
) -> None:
    assert score_outcome(action, realized, benchmark) is expected


@pytest.mark.parametrize(
    ("realized", "benchmark", "source", "was_correct", "expected"),
    [
        (0.10, 0.0, "price_series", True, (C, None)),
        (0.02, 0.05, "price_series", False, (M, None)),
        (0.10, 0.0, None, True, (C, None)),  # rows from before migration 010
        (0.10, NAN, "price_series", False, (U, UnscoredReason.NO_BENCHMARK_DATA)),
        (NAN, 0.01, "price_series", False, (U, UnscoredReason.NO_RETURN_DATA)),
        (0.10, 0.06, "stub", True, (U, UnscoredReason.STUB_DATA)),
        # the stored TATASTEEL row: stub realized vs NaN SPY → stub wins
        (0.10, NAN, "stub", False, (U, UnscoredReason.STUB_DATA)),
    ],
)
def test_stored_result(
    realized: float, benchmark: float, source: str | None, was_correct: bool, expected: tuple
) -> None:
    assert (
        stored_result(
            realized=realized, benchmark=benchmark, returns_source=source, was_correct=was_correct
        )
        == expected
    )


@pytest.mark.parametrize("bad", [NAN, INF, -INF])
@pytest.mark.parametrize("field", ["realized_return", "benchmark_return"])
def test_measurement_rejects_non_finite(field: str, bad: float) -> None:
    values = {
        "horizon": "1w",
        "realized_return": 0.1,
        "benchmark_return": 0.01,
        "returns_source": "price_series",
        "was_correct": True,
    }
    values[field] = bad
    with pytest.raises(ValidationError):
        OutcomeMeasurement(**values)


def test_horizon_sort_key_orders_by_duration() -> None:
    assert sorted(["3m", "1m", "1w"], key=horizon_sort_key) == list(HORIZON_ORDER)
    assert sorted(["6m", "1m", "1w"], key=horizon_sort_key) == ["1w", "1m", "6m"]
