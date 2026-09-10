"""Unit tests for quorum.ingestion.adapter golden shapes."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from quorum.ingestion.adapter import (
    MarketDataAdapter,
    df_to_ohlcv_records,
    format_technical_context,
    get_fundamentals_data,
    get_news_data,
)
from quorum.ingestion.base import SourceItem, SourceResult, utc_now
from quorum.ingestion.indicators import price_indicators

pytestmark = pytest.mark.unit


def _yahoo_result(*, stub: bool = False) -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="yahoo:quote:AAPL",
                span="Yahoo Finance quote",
                content="AAPL last price 190 USD",
                metadata={
                    "ticker": "AAPL",
                    "price": 190.0,
                    "pe_ratio": 28.0,
                    "beta": 1.1,
                    "short_name": "Apple Inc.",
                    "sector": "Technology",
                },
            )
        ],
        fetched_at=utc_now(),
        source_type="yahoo_finance",
        stub=stub,
    )


def _sec_result(*, stub: bool = False) -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="sec:0001:10-K",
                span="10-K · filed 2024-01-01",
                content="SEC filing snippet",
                metadata={
                    "form_type": "10-K",
                    "filing_date": "2024-01-01",
                    "accession_number": "0001",
                },
            )
        ],
        fetched_at=utc_now(),
        source_type="sec_edgar",
        stub=stub,
    )


def _news_result(*, stub: bool = False) -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="news:yahoo:AAPL:1",
                span="Yahoo Finance · today",
                content="Headline body",
                metadata={
                    "title": "Headline",
                    "url": "https://example.com/a",
                    "published_at": "2024-06-01",
                    "source": "Yahoo Finance",
                },
            )
        ],
        fetched_at=utc_now(),
        source_type="news",
        stub=stub,
    )


def _social_result(*, stub: bool = False) -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="social:reddit:AAPL:1",
                span="Reddit · r/stocks",
                content="Bullish post",
                metadata={"platform": "reddit", "url": "https://reddit.com/x"},
            )
        ],
        fetched_at=utc_now(),
        source_type="social",
        stub=stub,
    )


@pytest.mark.asyncio
async def test_get_fundamentals_data_keys_with_mocks() -> None:
    adapter = MarketDataAdapter(
        cache=None,
        yahoo=MagicMock(fetch=AsyncMock(return_value=_yahoo_result())),
        sec=MagicMock(fetch=AsyncMock(return_value=_sec_result())),
    )
    out = await adapter.get_fundamentals_data("mck", date="2024-06-01")

    assert out["ticker"] == "MCK"
    assert out["date"] == "2024-06-01"
    assert "source" in out
    assert "valuation" in out
    assert "company_profile" in out
    assert "financials" in out
    assert "sec_filings" in out


@pytest.mark.asyncio
async def test_get_news_data_keys_with_mocks() -> None:
    adapter = MarketDataAdapter(
        cache=None,
        news=MagicMock(fetch=AsyncMock(return_value=_news_result())),
    )
    out = await adapter.get_news_data("xyz", date="2024-06-02")

    assert out["ticker"] == "XYZ"
    assert out["date"] == "2024-06-02"
    assert "source" in out
    assert isinstance(out.get("articles"), list)
    assert len(out["articles"]) == 1
    assert "macro_indicators" in out


@pytest.mark.asyncio
async def test_get_sentiment_data_keys_placeholder() -> None:
    adapter = MarketDataAdapter(
        cache=None,
        news=MagicMock(fetch=AsyncMock(return_value=_news_result())),
        social=MagicMock(fetch=AsyncMock(return_value=_social_result())),
    )
    out = await adapter.get_sentiment_data("ab", date="2024-06-03")

    assert out["ticker"] == "AB"
    assert out["date"] == "2024-06-03"
    assert out["raw_article_count"] == 1
    assert "sentiment_scores" in out
    assert isinstance(out.get("social_posts"), list)


@pytest.mark.asyncio
async def test_get_technical_data_keys_with_mocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")

    # Bars must reach the as-of date, or the staleness guard discards them.
    idx = pd.date_range(end="2024-06-04", periods=60, freq="D")
    closes = [100 + (i % 7) * 2 + (i // 7) for i in range(60)]
    hist = pd.DataFrame({"Close": closes}, index=idx)

    mock_ticker = MagicMock()
    mock_ticker.history.return_value = hist
    mock_ticker.info = {"beta": 1.2}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("qqq", "2024-06-04")

    assert out["ticker"] == "QQQ"
    assert out["date"] == "2024-06-04"
    assert isinstance(out.get("ohlcv"), list)
    assert len(out["ohlcv"]) >= 1
    assert "indicators" in out
    assert out["indicators"].get("rsi_14") is not None


@pytest.mark.unit
def test_price_indicators_keeps_back_compat_keys() -> None:
    """`price_indicators` replaced `simple_price_indicators`; old keys must survive."""
    idx = pd.date_range("2024-01-01", periods=60, freq="D")
    closes = [100 + (i % 7) * 2 + (i // 7) for i in range(60)]
    frame = pd.DataFrame(
        {
            "Open": closes,
            "High": [c + 1 for c in closes],
            "Low": [c - 1 for c in closes],
            "Close": closes,
            "Volume": [1_000_000] * 60,
        },
        index=idx,
    )
    indicators = price_indicators(frame)
    assert indicators["rsi_14"] is not None
    assert indicators["sma_20"] is not None
    assert indicators["sma_50"] is not None
    # And the suite the old function could not produce.
    assert indicators["macd"] is not None
    assert indicators["atr"] is not None


@pytest.mark.unit
def test_df_to_ohlcv_records_json_safe() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    df = pd.DataFrame(
        {"Open": [1.0, 2.0, 3.0], "Close": [1.1, 2.1, 3.1]},
        index=idx,
    )
    records = df_to_ohlcv_records(df)
    assert len(records) == 3
    assert isinstance(records[0]["Open"], float)


@pytest.mark.unit
def test_format_technical_context_references_evidence_ids() -> None:
    data = {
        "date": "2024-06-04",
        "ohlcv": [{"Date": "2024-06-04", "Close": 150.25}],
        "indicators": {"rsi_14": 55.5, "sma_20": 148.0, "sma_50": 145.0},
    }
    text = format_technical_context(data, ["ev-123", "ev-456"])
    assert "ev-123" in text
    assert "150.25" in text
    assert "RSI(14)" in text


@pytest.mark.asyncio
async def test_module_level_getters_use_default_adapter() -> None:
    with patch(
        "quorum.ingestion.adapter.get_market_data_adapter",
        return_value=MarketDataAdapter(
            cache=None,
            news=MagicMock(fetch=AsyncMock(return_value=_news_result())),
        ),
    ):
        out = await get_news_data("AAPL")
    assert out["ticker"] == "AAPL"

    with patch(
        "quorum.ingestion.adapter.get_market_data_adapter",
        return_value=MarketDataAdapter(
            cache=None,
            yahoo=MagicMock(fetch=AsyncMock(return_value=_yahoo_result())),
            sec=MagicMock(fetch=AsyncMock(return_value=_sec_result())),
        ),
    ):
        out = await get_fundamentals_data("AAPL")
    assert "valuation" in out


@pytest.mark.asyncio
async def test_get_technical_data_stub_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    adapter = MarketDataAdapter(cache=None)
    out = await adapter.get_technical_data("AAPL", "2024-06-04")
    assert out["stub"] is True
    assert isinstance(out["ohlcv"], list)
