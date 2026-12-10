"""Unit tests for multi-source news ingestion."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from quorum.ingestion.base import NoMarketDataError
from quorum.ingestion.news import NewsSource
from quorum.ingestion.news_providers import (
    fetch_newsapi_articles,
    fetch_newsdata_articles,
    fetch_rss_bundle,
    fetch_with_fallback,
)

pytestmark = pytest.mark.unit

_NEWSAPI_PAYLOAD = {
    "status": "ok",
    "articles": [
        {
            "title": "Apple reports strong quarter",
            "description": "AAPL beat revenue estimates",
            "url": "https://www.reuters.com/markets/apple-earnings-123",
            "publishedAt": "2024-06-15T12:00:00Z",
            "source": {"name": "Reuters"},
        },
        {
            "title": "Apple reports strong quarter",
            "description": "Duplicate headline",
            "url": "https://www.reuters.com/markets/apple-earnings-123/",
            "publishedAt": "2024-06-15T12:00:00Z",
            "source": {"name": "Reuters"},
        },
        {
            "title": "Old Apple headline",
            "description": "AAPL legacy",
            "url": "https://example.com/old-aapl",
            "publishedAt": "2023-01-01T12:00:00Z",
            "source": {"name": "Example"},
        },
    ],
}

_NEWSDATA_PAYLOAD = {
    "status": "success",
    "results": [
        {
            "title": "Microsoft expands cloud footprint",
            "description": "MSFT invests in data centers",
            "link": "https://apnews.com/article/msft-cloud",
            "pubDate": "2024-06-10 12:00:00",
            "source_id": "apnews",
        }
    ],
}

_YAHOO_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Yahoo Finance</title>
    <item>
      <title>AAPL stock jumps on product news</title>
      <link>https://finance.yahoo.com/news/aapl-jumps-1.html</link>
      <description>Apple shares rose after launch</description>
      <pubDate>Tue, 15 Jun 2024 12:00:00 +0000</pubDate>
      <guid>aapl-jumps-1</guid>
    </item>
    <item>
      <title>Market wrap: tech leads gains</title>
      <link>https://finance.yahoo.com/news/market-wrap-1.html</link>
      <description>Broad market update</description>
      <pubDate>Mon, 14 Jun 2024 12:00:00 +0000</pubDate>
      <guid>market-wrap-1</guid>
    </item>
  </channel>
</rss>"""

_REUTERS_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Reuters Business</title>
    <item>
      <title>AAPL supplier chain update</title>
      <link>https://www.reuters.com/markets/aapl-supply-99</link>
      <description>Apple supply chain shifts</description>
      <pubDate>Wed, 16 Jun 2024 12:00:00 +0000</pubDate>
      <guid>reuters-aapl-99</guid>
    </item>
    <item>
      <title>Energy sector outlook</title>
      <link>https://www.reuters.com/markets/energy-outlook</link>
      <description>Oil prices steady</description>
      <pubDate>Wed, 16 Jun 2024 11:00:00 +0000</pubDate>
      <guid>reuters-energy</guid>
    </item>
  </channel>
</rss>"""

_AP_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>AP Business</title>
    <item>
      <title>Retail sales climb nationwide</title>
      <link>https://apnews.com/article/retail-sales</link>
      <description>Consumer spending rises</description>
      <pubDate>Wed, 16 Jun 2024 10:00:00 +0000</pubDate>
      <guid>ap-retail</guid>
    </item>
  </channel>
</rss>"""


class _FakeResponse:
    def __init__(
        self,
        *,
        json_data: Any | None = None,
        text: str = "",
        status_code: int = 200,
    ) -> None:
        self._json = json_data
        self.text = text
        self.status_code = status_code

    def json(self) -> Any:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "https://example.com"),
                response=httpx.Response(self.status_code),
            )


@pytest.mark.asyncio
async def test_fetch_newsapi_articles_shape() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSAPI_PAYLOAD))

    articles = await fetch_newsapi_articles(client, "AAPL", "test-newsapi-key")
    assert len(articles) == 3
    first = articles[0]
    assert first["title"] == "Apple reports strong quarter"
    assert first["source_provider"] == "newsapi"
    assert first["outlet"] == "Reuters"
    assert first["published_at"] == datetime(2024, 6, 15, 12, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_fetch_newsdata_articles_shape() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSDATA_PAYLOAD))

    articles = await fetch_newsdata_articles(client, "MSFT", "test-newsdata-key")
    assert len(articles) == 1
    article = articles[0]
    assert article["source_provider"] == "newsdata"
    assert article["url"] == "https://apnews.com/article/msft-cloud"
    assert article["published_at"] is not None


@pytest.mark.asyncio
async def test_fetch_rss_bundle_filters_and_dedupes() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)

    async def _route(url: str, **kwargs: object) -> _FakeResponse:
        if "finance.yahoo.com" in url:
            return _FakeResponse(text=_YAHOO_RSS)
        if "reuters.com" in url:
            return _FakeResponse(text=_REUTERS_RSS)
        if "apnews.com" in url:
            return _FakeResponse(text=_AP_RSS)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_route)

    articles = await fetch_rss_bundle(client, "AAPL", max_items=10)
    titles = {article["title"] for article in articles}
    assert "AAPL stock jumps on product news" in titles
    assert "AAPL supplier chain update" in titles
    assert "Market wrap: tech leads gains" not in titles
    assert "Retail sales climb nationwide" not in titles


@pytest.mark.asyncio
async def test_fetch_with_fallback_uses_newsapi_first() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSAPI_PAYLOAD))

    articles, provider = await fetch_with_fallback(
        client,
        "AAPL",
        news_api_key="news-key",
        newsdata_api_key="newsdata-key",
        max_items=10,
    )
    assert provider == "newsapi"
    assert len(articles) == 2  # duplicate URL deduped
    assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_fetch_with_fallback_degrades_to_newsdata() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(
        side_effect=[
            httpx.HTTPStatusError(
                "NewsAPI down",
                request=httpx.Request("GET", "https://newsapi.org"),
                response=httpx.Response(503),
            ),
            _FakeResponse(json_data=_NEWSDATA_PAYLOAD),
        ]
    )

    articles, provider = await fetch_with_fallback(
        client,
        "MSFT",
        news_api_key="news-key",
        newsdata_api_key="newsdata-key",
        max_items=10,
    )
    assert provider == "newsdata"
    assert len(articles) == 1
    assert articles[0]["source_provider"] == "newsdata"


@pytest.mark.asyncio
async def test_fetch_with_fallback_degrades_to_rss() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)

    async def _route(url: str, **kwargs: object) -> _FakeResponse:
        if "newsapi.org" in url:
            raise httpx.ConnectError("newsapi unreachable")
        if "newsdata.io" in url:
            raise httpx.ConnectError("newsdata unreachable")
        if "finance.yahoo.com" in url:
            return _FakeResponse(text=_YAHOO_RSS)
        if "reuters.com" in url:
            return _FakeResponse(text=_REUTERS_RSS)
        if "apnews.com" in url:
            return _FakeResponse(text=_AP_RSS)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_route)

    articles, provider = await fetch_with_fallback(
        client,
        "AAPL",
        news_api_key="news-key",
        newsdata_api_key="newsdata-key",
        max_items=10,
    )
    assert provider == "rss"
    assert articles
    assert all(article["source_provider"].endswith("_rss") for article in articles)


@pytest.mark.asyncio
async def test_fetch_with_fallback_since_filter() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSAPI_PAYLOAD))
    since = datetime(2024, 6, 1, tzinfo=UTC)

    articles, provider = await fetch_with_fallback(
        client,
        "AAPL",
        news_api_key="news-key",
        newsdata_api_key=None,
        since=since,
        max_items=10,
    )
    assert provider == "newsapi"
    assert len(articles) == 1  # since filter drops 2023 article; duplicate deduped
    assert all(article["published_at"] >= since for article in articles)


@pytest.mark.asyncio
async def test_news_source_live_mode_with_newsapi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("NEWS_API_KEY", "news-key")
    monkeypatch.delenv("NEWSDATA_API_KEY", raising=False)

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSAPI_PAYLOAD))

    result = await NewsSource(client=client).fetch("AAPL")
    assert result.stub is False
    assert result.source_type == "news"
    assert len(result.items) == 2  # deduped + capped path in normalize
    item = result.items[0]
    assert item.metadata["source_provider"] == "newsapi"
    assert item.metadata["outlet"]
    assert item.metadata["url"]
    assert item.metadata["published_at"]
    assert item.metadata["authority_score"] >= 0.9


@pytest.mark.asyncio
async def test_news_source_since_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("NEWS_API_KEY", "news-key")

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(json_data=_NEWSAPI_PAYLOAD))
    since = datetime(2024, 6, 1, tzinfo=UTC)

    result = await NewsSource(client=client).fetch("AAPL", since=since)
    assert result.stub is False
    assert len(result.items) == 1
    for item in result.items:
        published = datetime.fromisoformat(item.metadata["published_at"].replace("Z", "+00:00"))
        assert published >= since


@pytest.mark.asyncio
async def test_news_source_stub_env(ingestion_stub_env: None) -> None:
    result = await NewsSource().fetch("AAPL")
    assert result.stub is True
    assert all(item.metadata.get("stub") for item in result.items)


@pytest.mark.asyncio
async def test_news_source_all_providers_fail_declines_without_stub_headlines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("NEWS_API_KEY", "news-key")
    monkeypatch.setenv("NEWSDATA_API_KEY", "newsdata-key")

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(side_effect=httpx.ConnectError("network down"))

    # D10: live mode never invents generic headlines.
    with pytest.raises(NoMarketDataError):
        await NewsSource(client=client).fetch("AAPL")
