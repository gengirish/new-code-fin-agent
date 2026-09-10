"""Vendor error taxonomy and symbol normalization unit tests.

Fully offline: every vendor call is stubbed with a fake httpx response.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from quorum.ingestion.base import (
    NoMarketDataError,
    SourceError,
    VendorError,
    VendorNotConfiguredError,
    VendorRateLimitError,
    crypto_base,
    is_vendor_safe,
    normalize_symbol,
    normalize_ticker,
    raise_for_throttle,
    stub_reason_for,
)
from quorum.ingestion.news_providers import (
    fetch_newsapi_articles,
    fetch_newsdata_articles,
    fetch_with_fallback,
)
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import fetch_reddit_posts, fetch_stocktwits_messages
from quorum.ingestion.yahoo import YahooFinanceSource

pytestmark = pytest.mark.unit


class _FakeResponse:
    def __init__(
        self,
        *,
        json_data: Any = None,
        text: str = "",
        status_code: int = 200,
    ) -> None:
        self._json = json_data if json_data is not None else {}
        self.text = text
        self.status_code = status_code

    def json(self) -> Any:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "https://example.test"),
                response=None,  # type: ignore[arg-type]
            )


def _client(*, response: _FakeResponse | None = None, side_effect: Any = None) -> AsyncMock:
    client = AsyncMock(spec=httpx.AsyncClient)
    if side_effect is not None:
        client.get = AsyncMock(side_effect=side_effect)
    else:
        client.get = AsyncMock(return_value=response)
    return client


# ---------------------------------------------------------------------------
# Taxonomy shape and back-compat
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc",
    [
        NoMarketDataError("AAPL", "AAPL", "empty"),
        VendorRateLimitError("throttled"),
        VendorNotConfiguredError("no key"),
    ],
)
def test_every_vendor_error_is_still_a_source_error(exc: Exception) -> None:
    """Existing ``except SourceError`` call sites keep catching everything."""
    try:
        raise exc
    except SourceError as caught:
        assert caught is exc
    else:  # pragma: no cover - defensive
        pytest.fail("SourceError did not catch the typed vendor error")


def test_vendor_error_is_an_alias_of_source_error() -> None:
    assert VendorError is SourceError


def test_not_configured_is_still_caught_as_value_error() -> None:
    """Callers that already catch ValueError for missing config keep working."""
    try:
        raise VendorNotConfiguredError("NEWS_API_KEY is not configured")
    except ValueError as caught:
        assert isinstance(caught, VendorNotConfiguredError)
    else:  # pragma: no cover - defensive
        pytest.fail("ValueError did not catch VendorNotConfiguredError")


def test_no_market_data_carries_both_symbols_and_detail() -> None:
    exc = NoMarketDataError("XAUUSD+", "GC=F", "empty chart.result")
    assert exc.symbol == "XAUUSD+"
    assert exc.canonical == "GC=F"
    assert exc.detail == "empty chart.result"
    message = str(exc)
    assert "'XAUUSD+'" in message
    assert "'GC=F'" in message
    assert "empty chart.result" in message


def test_no_market_data_defaults_canonical_to_requested_symbol() -> None:
    exc = NoMarketDataError("AAPL")
    assert exc.canonical == "AAPL"
    assert "queried as" not in str(exc)


def test_empty_and_stale_share_one_type_and_differ_only_in_detail() -> None:
    """One type per caller reaction, not per human-describable cause."""
    empty = NoMarketDataError("AAPL", "AAPL", "empty chart history")
    stale = NoMarketDataError("AAPL", "AAPL", "newest bar 2020-01-02 is 900 days old")
    assert type(empty) is type(stale)
    assert empty.detail != stale.detail


def test_stub_reason_for_maps_each_type() -> None:
    assert stub_reason_for(NoMarketDataError("AAPL")) == "no_market_data"
    assert stub_reason_for(VendorRateLimitError("x")) == "vendor_rate_limited"
    assert stub_reason_for(VendorNotConfiguredError("x")) == "vendor_not_configured"
    assert stub_reason_for(httpx.ConnectError("down")) == "network_unavailable"


def test_raise_for_throttle_only_fires_on_configured_statuses() -> None:
    raise_for_throttle(_FakeResponse(status_code=200), vendor="Test")
    raise_for_throttle(_FakeResponse(status_code=403), vendor="Test")
    with pytest.raises(VendorRateLimitError):
        raise_for_throttle(_FakeResponse(status_code=429), vendor="Test", symbol="AAPL")
    with pytest.raises(VendorRateLimitError):
        raise_for_throttle(
            _FakeResponse(status_code=403),
            vendor="SEC",
            statuses=frozenset({403, 429}),
        )


# ---------------------------------------------------------------------------
# Symbol normalization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # broker CFD marker + metals alias
        ("XAUUSD+", "GC=F"),
        ("xauusd", "GC=F"),
        ("GOLD", "GC=F"),
        ("XAGUSD", "SI=F"),
        # energy
        ("USOIL", "CL=F"),
        ("UKOIL", "BZ=F"),
        # index CFDs
        ("US500", "^GSPC"),
        ("NAS100", "^NDX"),
        ("GER40", "^GDAXI"),
        # forex
        ("EURUSD", "EURUSD=X"),
        ("usdjpy", "USDJPY=X"),
        ("GBPCHF+", "GBPCHF=X"),
        # crypto, dashed or not, stablecoin quotes fold to USD
        ("BTCUSD", "BTC-USD"),
        ("BTC-USDT", "BTC-USD"),
        ("ETHUSDC", "ETH-USD"),
        # already canonical / plain equities pass through
        ("AAPL", "AAPL"),
        ("brk.b", "BRK.B"),
        ("GC=F", "GC=F"),
        ("^GSPC", "^GSPC"),
    ],
)
def test_normalize_symbol_resolves_broker_conventions(raw: str, expected: str) -> None:
    assert normalize_symbol(raw) == expected


@pytest.mark.parametrize("raw", ["ZZZQQQ", "NOTATICKER", "FOO!!", ""])
def test_unresolvable_symbols_are_returned_unchanged_not_raised(raw: str) -> None:
    """An unknown symbol is not an error — it is passed through."""
    assert normalize_symbol(raw) == (raw.strip().upper() if raw.strip() else raw)


def test_crypto_base_recognises_forms_and_rejects_equities() -> None:
    assert crypto_base("BTC-USD") == "BTC"
    assert crypto_base("btcusdt") == "BTC"
    assert crypto_base("AAPL") is None
    assert crypto_base(None) is None  # type: ignore[arg-type]


def test_is_vendor_safe() -> None:
    assert is_vendor_safe("GC=F")
    assert is_vendor_safe("^GSPC")
    assert is_vendor_safe("BRK.B")
    assert not is_vendor_safe("FOO!!")
    assert not is_vendor_safe("")


def test_normalize_ticker_resolves_and_stays_back_compatible() -> None:
    assert normalize_ticker("aapl") == "AAPL"
    assert normalize_ticker("XAUUSD+") == "GC=F"
    assert normalize_ticker("US500") == "^GSPC"
    for bad in ["", "   ", "FOO!!", "@@@"]:
        with pytest.raises(SourceError):
            normalize_ticker(bad)


# ---------------------------------------------------------------------------
# Yahoo raises the typed errors
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_yahoo_quote_429_raises_rate_limit() -> None:
    source = YahooFinanceSource()
    client = _client(response=_FakeResponse(status_code=429, json_data={}))
    with pytest.raises(VendorRateLimitError):
        await source._fetch_quote(client, "AAPL", requested="AAPL")


@pytest.mark.asyncio
async def test_yahoo_empty_quote_raises_no_market_data_with_both_symbols() -> None:
    source = YahooFinanceSource()
    client = _client(response=_FakeResponse(json_data={"quoteResponse": {"result": []}}))
    with pytest.raises(NoMarketDataError) as excinfo:
        await source._fetch_quote(client, "GC=F", requested="XAUUSD+")
    assert excinfo.value.symbol == "XAUUSD+"
    assert excinfo.value.canonical == "GC=F"
    assert "empty" in excinfo.value.detail


@pytest.mark.asyncio
async def test_yahoo_quote_without_price_fields_raises_no_market_data() -> None:
    source = YahooFinanceSource()
    payload = {"quoteResponse": {"result": [{"symbol": "AAPL"}]}}
    client = _client(response=_FakeResponse(json_data=payload))
    with pytest.raises(NoMarketDataError):
        await source._fetch_quote(client, "AAPL", requested="AAPL")


def _chart_payload(timestamps: list[int], closes: list[float]) -> dict[str, Any]:
    return {
        "chart": {
            "result": [
                {
                    "timestamp": timestamps,
                    "indicators": {"quote": [{"close": closes}]},
                }
            ]
        }
    }


@pytest.mark.asyncio
async def test_yahoo_stale_bars_raise_no_market_data_same_type_as_empty() -> None:
    source = YahooFinanceSource()
    stale = datetime.now(UTC) - timedelta(days=90)
    client = _client(
        response=_FakeResponse(json_data=_chart_payload([int(stale.timestamp())], [10.0]))
    )
    with pytest.raises(NoMarketDataError) as excinfo:
        await source._fetch_chart_bars(client, "AAPL", requested="AAPL")
    assert "days old" in excinfo.value.detail


@pytest.mark.asyncio
async def test_yahoo_fresh_bars_do_not_raise() -> None:
    source = YahooFinanceSource()
    fresh = datetime.now(UTC) - timedelta(days=1)
    client = _client(
        response=_FakeResponse(json_data=_chart_payload([int(fresh.timestamp())], [10.0]))
    )
    bars = await source._fetch_chart_bars(client, "AAPL", requested="AAPL")
    assert len(bars) == 1


@pytest.mark.asyncio
async def test_yahoo_fetch_labels_the_stub_with_the_typed_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Behaviourally safe: still a labelled stub, now with an unambiguous cause."""
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    client = _client(response=_FakeResponse(status_code=429, json_data={}))
    result = await YahooFinanceSource(client=client).fetch("AAPL")
    assert result.stub is True
    assert result.items[0].metadata["stub_reason"] == "vendor_rate_limited"


# ---------------------------------------------------------------------------
# News providers raise the typed errors
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_newsapi_missing_key_raises_not_configured() -> None:
    with pytest.raises(VendorNotConfiguredError):
        await fetch_newsapi_articles(_client(response=_FakeResponse()), "AAPL", "")
    with pytest.raises(ValueError):
        await fetch_newsdata_articles(_client(response=_FakeResponse()), "AAPL", "   ")


@pytest.mark.asyncio
async def test_newsapi_429_raises_rate_limit() -> None:
    client = _client(response=_FakeResponse(status_code=429, json_data={}))
    with pytest.raises(VendorRateLimitError):
        await fetch_newsapi_articles(client, "AAPL", "key")


@pytest.mark.asyncio
async def test_newsapi_documented_throttle_envelope_raises_rate_limit() -> None:
    payload = {"status": "error", "code": "rateLimited", "message": "too many requests"}
    client = _client(response=_FakeResponse(json_data=payload))
    with pytest.raises(VendorRateLimitError):
        await fetch_newsapi_articles(client, "AAPL", "key")


@pytest.mark.asyncio
async def test_newsapi_bad_key_envelope_raises_not_configured() -> None:
    payload = {"status": "error", "code": "apiKeyInvalid", "message": "bad key"}
    client = _client(response=_FakeResponse(json_data=payload))
    with pytest.raises(VendorNotConfiguredError):
        await fetch_newsapi_articles(client, "AAPL", "key")


@pytest.mark.asyncio
async def test_news_fallback_skips_throttled_vendor_and_reaches_the_next() -> None:
    """A throttled vendor is skipped, not fatal — the RSS feed still answers."""
    rss = (
        "<rss><channel><title>Feed</title><item>"
        "<title>AAPL rallies on strong guidance</title>"
        "<link>https://example.test/a</link>"
        "<description>AAPL news</description>"
        "</item></channel></rss>"
    )

    async def _get(url: str, **_kwargs: Any) -> _FakeResponse:
        if "newsapi" in url:
            return _FakeResponse(status_code=429, json_data={})
        return _FakeResponse(text=rss)

    client = _client(side_effect=_get)
    articles, provider = await fetch_with_fallback(
        client,
        "AAPL",
        news_api_key="key",
        newsdata_api_key=None,
    )
    assert provider == "rss"
    assert articles


@pytest.mark.asyncio
async def test_news_fallback_exhausted_raises_no_market_data() -> None:
    client = _client(side_effect=httpx.ConnectError("network down"))
    with pytest.raises(NoMarketDataError) as excinfo:
        await fetch_with_fallback(client, "AAPL", news_api_key="key", newsdata_api_key="key2")
    assert excinfo.value.symbol == "AAPL"


# ---------------------------------------------------------------------------
# SEC raises the typed errors
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sec_403_throttle_raises_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """EDGAR answers excessive traffic with 403, not 429."""
    monkeypatch.setattr("quorum.ingestion.sec.acquire", AsyncMock(return_value=True))
    source = SECEdgarSource()
    client = _client(response=_FakeResponse(status_code=403, text=""))
    with pytest.raises(VendorRateLimitError):
        await source._resolve_cik(client, "AAPL", requested="AAPL")


@pytest.mark.asyncio
async def test_sec_local_rate_limiter_raises_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("quorum.ingestion.sec.acquire", AsyncMock(return_value=False))
    source = SECEdgarSource()
    with pytest.raises(VendorRateLimitError):
        await source._resolve_cik(_client(response=_FakeResponse()), "AAPL")


@pytest.mark.asyncio
async def test_sec_unknown_ticker_raises_no_market_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setattr("quorum.ingestion.sec.acquire", AsyncMock(return_value=True))
    client = _client(response=_FakeResponse(text="msft\t0000789019\n"))
    with pytest.raises(NoMarketDataError) as excinfo:
        await SECEdgarSource(client=client).fetch("AAPL")
    assert excinfo.value.symbol == "AAPL"
    assert "CIK" in excinfo.value.detail


@pytest.mark.asyncio
async def test_sec_bad_submissions_payload_raises_no_market_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("quorum.ingestion.sec.acquire", AsyncMock(return_value=True))
    source = SECEdgarSource()
    client = _client(response=_FakeResponse(json_data=["not", "a", "dict"]))
    with pytest.raises(NoMarketDataError):
        await source._fetch_submissions(client, "0000320193")


# ---------------------------------------------------------------------------
# Social degrades per-vendor rather than failing the whole source
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stocktwits_throttle_degrades_to_no_posts() -> None:
    client = _client(response=_FakeResponse(status_code=429, json_data={}))
    assert await fetch_stocktwits_messages(client, "AAPL") == []


@pytest.mark.asyncio
async def test_stocktwits_empty_stream_degrades_to_no_posts() -> None:
    client = _client(response=_FakeResponse(json_data={"messages": []}))
    assert await fetch_stocktwits_messages(client, "AAPL") == []


@pytest.mark.asyncio
async def test_reddit_throttle_skips_the_subreddit() -> None:
    client = _client(response=_FakeResponse(status_code=429, json_data={}))
    assert await fetch_reddit_posts(client, "AAPL") == []
