"""Unit tests for international suffix-aware benchmark routing."""

from __future__ import annotations

import pytest
from quorum.domain.benchmarks import DEFAULT_BENCHMARK, benchmark_for


@pytest.mark.parametrize(
    ("ticker", "expected"),
    [
        ("AAPL", "SPY"),
        ("7203.T", "^N225"),
        ("VOD.L", "^FTSE"),
        ("0700.HK", "^HSI"),
        ("SAP.DE", "^GDAXI"),
        ("TATASTEEL.NS", "^NSEI"),
        ("500470.BO", "^BSESN"),
    ],
)
def test_benchmark_for_routing(ticker: str, expected: str) -> None:
    assert benchmark_for(ticker) == expected


@pytest.mark.parametrize(
    ("ticker", "expected"),
    [
        ("7203.t", "^N225"),
        ("vod.l", "^FTSE"),
        ("0700.hk", "^HSI"),
        ("sap.de", "^GDAXI"),
        ("aapl", "SPY"),
    ],
)
def test_benchmark_for_lowercase_input(ticker: str, expected: str) -> None:
    assert benchmark_for(ticker) == expected


def test_default_benchmark_constant() -> None:
    assert DEFAULT_BENCHMARK == "SPY"
    assert benchmark_for("MSFT") == "SPY"


def test_benchmark_for_custom_default() -> None:
    assert benchmark_for("MSFT", default="^GSPC") == "^GSPC"
    # Suffix routing overrides the custom default.
    assert benchmark_for("7203.T", default="^GSPC") == "^N225"


def test_benchmark_for_empty_and_whitespace() -> None:
    assert benchmark_for("") == "SPY"
    assert benchmark_for("  AAPL  ") == "SPY"
