"""Offline tests for the stockstats indicator suite and the verified snapshot.

Everything runs against a synthetic in-memory OHLCV frame — no network, no LLM.
"""

from __future__ import annotations

import pandas as pd
import pytest
from quorum.ingestion.indicators import (
    DEFAULT_INDICATORS,
    INDICATOR_GUIDANCE,
    build_verified_market_snapshot,
    compute_indicators,
    format_indicator_guidance,
    normalize_ohlcv_frame,
    price_indicators,
)


def _ohlcv(start: str = "2024-01-01", periods: int = 260) -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=periods)
    closes = [100.0 + (i % 17) - (i % 5) + i * 0.1 for i in range(len(dates))]
    return pd.DataFrame(
        {
            "Date": dates,
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": closes,
            "Volume": [1_000_000 + i * 1_000 for i in range(len(dates))],
        }
    )


class TestNormalizeFrame:
    def test_accepts_adapter_row_dicts(self):
        records = _ohlcv(periods=30).to_dict("records")
        for rec in records:
            rec["Date"] = rec["Date"].isoformat()
        df = normalize_ohlcv_frame(records)
        assert list(df.columns[:1]) == ["Date"]
        assert len(df) == 30

    def test_accepts_datetime_index_and_lowercase_columns(self):
        raw = _ohlcv(periods=10).set_index("Date")
        raw.columns = [c.lower() for c in raw.columns]
        df = normalize_ohlcv_frame(raw)
        assert {"Date", "Open", "High", "Low", "Close", "Volume"} <= set(df.columns)
        assert len(df) == 10

    def test_empty_and_garbage_inputs_do_not_raise(self):
        assert normalize_ohlcv_frame(None).empty
        assert normalize_ohlcv_frame(pd.DataFrame()).empty
        assert normalize_ohlcv_frame(42).empty


class TestComputeIndicators:
    def test_full_suite_is_populated(self):
        values = compute_indicators(_ohlcv())
        assert set(values) == set(DEFAULT_INDICATORS)
        assert all(values[name] is not None for name in DEFAULT_INDICATORS)

    def test_unknown_indicator_degrades_to_none_without_killing_the_set(self):
        values = compute_indicators(_ohlcv(), ["rsi", "not_a_real_indicator", "macd"])
        assert values["not_a_real_indicator"] is None
        assert values["rsi"] is not None
        assert values["macd"] is not None

    def test_short_series_degrades_instead_of_raising(self):
        values = compute_indicators(_ohlcv(periods=5))
        assert set(values) == set(DEFAULT_INDICATORS)
        # 200-SMA cannot be meaningful on 5 rows, but nothing raises.
        assert values["close_200_sma"] is None or isinstance(values["close_200_sma"], float)

    def test_missing_volume_only_kills_volume_indicators(self):
        df = _ohlcv(periods=60).drop(columns=["Volume"])
        values = compute_indicators(df)
        assert values["vwma"] is None
        assert values["rsi"] is not None

    def test_as_of_excludes_later_rows(self):
        df = _ohlcv(periods=60)
        cut = df["Date"].iloc[30]
        full = compute_indicators(df)
        trimmed = compute_indicators(df, as_of=cut)
        assert full["close_10_ema"] != trimmed["close_10_ema"]


class TestLegacyShape:
    def test_legacy_keys_are_preserved(self):
        out = price_indicators(_ohlcv())
        for key in ("rsi_14", "sma_20", "sma_50"):
            assert key in out and out[key] is not None
        # The full suite is present alongside them.
        assert set(DEFAULT_INDICATORS) <= set(out)


class TestGuidance:
    def test_every_default_indicator_has_guidance(self):
        for name in DEFAULT_INDICATORS:
            assert name in INDICATOR_GUIDANCE

    def test_rendered_guidance_mentions_usage_and_tips(self):
        block = format_indicator_guidance(["rsi"])
        assert "RSI" in block
        assert "Usage:" in block
        assert "Tips:" in block


class TestVerifiedSnapshot:
    def test_excludes_rows_after_the_as_of_date(self):
        df = _ohlcv(periods=120)
        future = pd.DataFrame(
            {
                "Date": [pd.Timestamp("2030-01-02")],
                "Open": [999.0],
                "High": [999.0],
                "Low": [999.0],
                "Close": [999.0],
                "Volume": [999],
            }
        )
        data = pd.concat([df, future], ignore_index=True)
        as_of = df["Date"].iloc[-1].strftime("%Y-%m-%d")

        snap = build_verified_market_snapshot("COF", as_of, data)
        assert "999.00" not in snap
        assert f"Latest trading row used: {as_of}" in snap

    def test_latest_row_matches_last_row_on_or_before_as_of(self):
        df = _ohlcv(periods=120)
        # A Saturday: the snapshot must fall back to the preceding trading row.
        friday = df[df["Date"].dt.dayofweek == 4]["Date"].iloc[-2]
        saturday = friday + pd.Timedelta(days=1)

        snap = build_verified_market_snapshot("cof", saturday.strftime("%Y-%m-%d"), df)
        expected_close = df.loc[df["Date"] == friday, "Close"].iloc[0]
        assert f"Latest trading row used: {friday:%Y-%m-%d}" in snap
        assert f"| Close | {expected_close:.2f} |" in snap
        assert "VERIFIED MARKET DATA SNAPSHOT FOR COF" in snap.upper()

    def test_broken_indicator_does_not_sink_the_snapshot(self):
        snap = build_verified_market_snapshot(
            "COF",
            "2024-06-03",
            _ohlcv(periods=120),
            indicators=["rsi", "not_a_real_indicator", "macd"],
        )
        assert "| not_a_real_indicator | N/A" in snap
        assert "Latest verified OHLCV row" in snap
        # The working indicators still carry real numbers.
        rsi_row = next(ln for ln in snap.splitlines() if ln.startswith("| rsi |"))
        assert "N/A" not in rsi_row

    def test_short_series_degrades_gracefully(self):
        snap = build_verified_market_snapshot("COF", "2024-01-12", _ohlcv(periods=6))
        assert "Verified market data snapshot for COF" in snap
        assert "close_200_sma" in snap

    def test_recent_closes_capped_at_thirty_rows(self):
        df = _ohlcv(periods=120)
        as_of = df["Date"].iloc[-1].strftime("%Y-%m-%d")
        snap = build_verified_market_snapshot("COF", as_of, df, look_back_days=999)
        close_rows = [ln for ln in snap.splitlines() if ln.startswith("| 20")]
        assert 0 < len(close_rows) <= 30

    def test_snapshot_ends_with_the_source_of_truth_instruction(self):
        snap = build_verified_market_snapshot("COF", "2024-06-03", _ohlcv(periods=120))
        tail = snap.splitlines()[-1]
        assert "source of truth" in tail
        assert "flag the discrepancy" in tail
        assert "historical validation" in tail
        assert "percentage moves" in tail

    def test_raises_when_no_rows_on_or_before_date(self):
        with pytest.raises(ValueError):
            build_verified_market_snapshot("COF", "1999-01-01", _ohlcv(periods=30))

    def test_raises_on_empty_data(self):
        with pytest.raises(ValueError):
            build_verified_market_snapshot("COF", "2024-06-03", pd.DataFrame())
