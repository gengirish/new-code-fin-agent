"""Yahoo Finance ingestion metadata JSON safety."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from quorum.ingestion.base import json_safe
from quorum.ingestion.yahoo import YahooFinanceSource


def test_ohlcv_metadata_is_json_serializable() -> None:
    source = YahooFinanceSource()
    bars = [
        {
            "date": datetime(2026, 7, 10, tzinfo=UTC).date(),
            "open": 380.0,
            "high": 386.0,
            "low": 379.0,
            "close": 385.1,
            "volume": 24_111_839,
        }
    ]
    items = source._normalize_ohlcv_bars("MSFT", bars)
    assert items
    payload = json.dumps(json_safe(items[0].metadata))
    assert "2026-07-10" in payload
    assert "date" in payload
