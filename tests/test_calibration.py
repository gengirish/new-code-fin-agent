"""Shared scoring math, and the Phase III harness staying on the same code path."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from quorum.domain import calibration as cal

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[1]


def test_brier_known_value() -> None:
    scored = [(0.9, 1.0), (0.2, 0.0), (0.6, 0.0), (0.5, 1.0)]
    # (0.01 + 0.04 + 0.36 + 0.25) / 4
    assert cal.brier_score(scored) == pytest.approx(0.165)
    assert cal.brier_score([]) is None


def test_always_half_has_brier_quarter_and_log_loss_ln2() -> None:
    scored = [(0.5, 1.0), (0.5, 0.0), (0.5, 0.0), (0.5, 1.0)]
    assert cal.brier_score(scored) == pytest.approx(0.25)
    assert cal.log_loss(scored) == pytest.approx(math.log(2))


def test_log_loss_is_finite_for_confident_misses() -> None:
    value = cal.log_loss([(1.0, 0.0), (0.0, 1.0)])
    assert value is not None
    assert math.isfinite(value)
    assert value == pytest.approx(-math.log(cal.LOG_LOSS_EPS))


def test_threshold_accuracy_counts_half_as_positive() -> None:
    scored = [(0.7, 1.0), (0.3, 0.0), (0.5, 0.0), (0.5, 1.0)]
    assert cal.threshold_accuracy(scored) == pytest.approx(0.75)


def test_ece_known_value_with_decile_bins() -> None:
    # bin [0.8,0.9): mean p 0.85, observed 0.5 -> gap 0.35 on 4 of 6 cases
    # bin [0.1,0.2): mean p 0.15, observed 0.0 -> gap 0.15 on 2 of 6 cases
    scored = [(0.85, 1.0), (0.85, 1.0), (0.85, 0.0), (0.85, 0.0), (0.15, 0.0), (0.15, 0.0)]
    expected = (4 / 6) * 0.35 + (2 / 6) * 0.15
    assert cal.expected_calibration_error(scored, cal.DECILE_BINS) == pytest.approx(expected)


def test_probability_one_lands_in_top_decile() -> None:
    rows = cal.reliability_bins([(1.0, 1.0)], cal.DECILE_BINS)
    assert rows[-1]["count"] == 1
    assert rows[-1]["upper"] == 1.0


def test_bootstrap_ci_shape_and_determinism() -> None:
    scored = [(0.7, 1.0), (0.6, 0.0), (0.4, 0.0), (0.8, 1.0), (0.3, 0.0), (0.55, 1.0)] * 10
    first = cal.bootstrap_ci(scored, cal.brier_score, n_resamples=300)
    again = cal.bootstrap_ci(scored, cal.brier_score, n_resamples=300)
    assert first is not None
    assert first == again
    point = cal.brier_score(scored)
    assert point is not None
    assert first[0] <= point <= first[1]
    assert first[0] < first[1]
    other_seed = cal.bootstrap_ci(scored, cal.brier_score, n_resamples=300, seed=7)
    assert other_seed != first


def test_bootstrap_ci_needs_two_cases() -> None:
    assert cal.bootstrap_ci([(0.5, 1.0)], cal.brier_score) is None


def test_bootstrap_interval_narrows_with_more_data() -> None:
    base = [(0.7, 1.0), (0.6, 0.0), (0.4, 0.0), (0.8, 1.0)]
    small = cal.bootstrap_ci(base * 3, cal.brier_score, n_resamples=400)
    large = cal.bootstrap_ci(base * 60, cal.brier_score, n_resamples=400)
    assert small is not None
    assert large is not None
    assert (large[1] - large[0]) < (small[1] - small[0])


def test_phase3_harness_numbers_unchanged_after_refactor() -> None:
    """The harness now delegates to quorum.domain.calibration; its output must not move."""
    from scripts.phase3_harness import arms as arms_mod
    from scripts.phase3_harness import scoring

    golden = json.loads((_ROOT / "tests/fixtures/phase3_scoring_golden.json").read_text())
    runs = [
        json.loads(line)
        for line in (_ROOT / "docs/phase3/evidence/runs.jsonl").read_text().splitlines()
        if line.strip()
    ]
    for key, expected in golden["arms"].items():
        assert scoring.aggregate(runs, arms_mod.ARMS[key]) == expected
        assert json.loads(json.dumps(scoring.calibration_bins(runs, key))) == golden["bins"][key]
    assert scoring.expected_calibration_error is cal.expected_calibration_error
