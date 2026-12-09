"""Benchmark symbol resolution — international suffix-aware routing.

Dependency-free port of ``TradingAgentsConfig.benchmark_for`` from the
financial-data-ingestion reference project. Maps exchange suffixes to their
primary index benchmark; everything else falls back to the configured default
(``Settings.DEFAULT_BENCHMARK``), which itself defaults to ``SPY``.
"""

from __future__ import annotations

# Suffix -> benchmark index symbol. Suffixes are matched uppercase.
_SUFFIX_BENCHMARKS: dict[str, str] = {
    ".T": "^N225",  # Tokyo -> Nikkei 225
    ".L": "^FTSE",  # London -> FTSE 100
    ".HK": "^HSI",  # Hong Kong -> Hang Seng
    ".DE": "^GDAXI",  # Frankfurt -> DAX
    ".NS": "^NSEI",  # National Stock Exchange of India -> Nifty 50
    ".BO": "^BSESN",  # Bombay Stock Exchange -> Sensex
}

DEFAULT_BENCHMARK = "SPY"


def benchmark_for(ticker: str, default: str | None = None) -> str:
    """Resolve the benchmark symbol for a ticker (international suffix aware).

    Uppercase-safe: lowercase input (e.g. ``7203.t``) routes identically. Any
    ticker without a recognized suffix returns ``default`` when provided, else
    the module-level ``DEFAULT_BENCHMARK`` (``SPY``).
    """
    normalized = (ticker or "").strip().upper()
    for suffix, benchmark in _SUFFIX_BENCHMARKS.items():
        if normalized.endswith(suffix):
            return benchmark
    return default or DEFAULT_BENCHMARK
