"""Unit tests for social ingestion (Reddit + StockTwits)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from quorum.ingestion.base import NoMarketDataError
from quorum.ingestion.social import (
    SocialSource,
    fetch_reddit_posts,
    fetch_stocktwits_messages,
)

pytestmark = pytest.mark.unit

_REDDIT_PAYLOAD = {
    "data": {
        "children": [
            {
                "data": {
                    "id": "abc123",
                    "title": "AAPL to the moon\nreally",
                    "subreddit": "wallstreetbets",
                    "score": 123,
                    "created_utc": 1_700_000_000,
                    "url": "https://reddit.com/r/wallstreetbets/x",
                    "selftext": "long body " * 60,
                }
            }
        ]
    }
}

_STOCKTWITS_PAYLOAD = {
    "messages": [
        {
            "id": 99,
            "body": "bullish on $AAPL\nbig",
            "created_at": "2024-06-01T00:00:00Z",
            "user": {"username": "trader1"},
            "entities": {"sentiment": {"basic": "Bullish"}},
        },
        {
            "id": 100,
            "body": "no label here",
            "created_at": "2024-06-01T00:01:00Z",
            "user": {"username": "trader2"},
            "entities": {"sentiment": None},
        },
    ]
}


class _FakeResponse:
    def __init__(self, json_data: Any, status_code: int = 200) -> None:
        self._json = json_data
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
async def test_fetch_reddit_posts_shape() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(_REDDIT_PAYLOAD))

    with patch("quorum.ingestion.social.asyncio.sleep", new=AsyncMock()):
        posts = await fetch_reddit_posts(client, "AAPL", limit=5)

    assert isinstance(posts, list)
    assert len(posts) <= 5
    assert posts
    post = posts[0]
    assert post["post_id"] == "abc123"
    assert post["score"] == 123
    assert "\n" not in post["title"]
    assert post["selftext_excerpt"].endswith("...")


@pytest.mark.asyncio
async def test_fetch_reddit_posts_rate_limited_returns_empty() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse({}, status_code=429))

    with patch("quorum.ingestion.social.asyncio.sleep", new=AsyncMock()):
        posts = await fetch_reddit_posts(client, "AAPL")

    assert posts == []


@pytest.mark.asyncio
async def test_fetch_stocktwits_messages_shape() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_FakeResponse(_STOCKTWITS_PAYLOAD))

    messages = await fetch_stocktwits_messages(client, "aapl", limit=20)
    assert len(messages) == 2
    first = messages[0]
    assert first["post_id"] == "99"
    assert first["sentiment"] == "Bullish"
    assert first["username"] == "trader1"
    assert "\n" not in first["body"]
    assert messages[1]["sentiment"] is None


@pytest.mark.asyncio
async def test_fetch_stocktwits_messages_network_error_returns_empty() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(side_effect=httpx.TimeoutException("slow"))

    assert await fetch_stocktwits_messages(client, "AAPL") == []


@pytest.mark.asyncio
async def test_social_source_live_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(
        side_effect=[
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_STOCKTWITS_PAYLOAD),
        ]
    )

    with patch("quorum.ingestion.social.asyncio.sleep", new=AsyncMock()):
        result = await SocialSource(client=client).fetch("AAPL")

    assert result.stub is False
    assert result.source_type == "social"
    assert len(result.items) >= 2
    platforms = {item.metadata["platform"] for item in result.items}
    assert platforms == {"reddit", "stocktwits"}
    for item in result.items:
        assert item.source_ref
        assert item.span
        assert item.metadata.get("stub") is False


@pytest.mark.asyncio
async def test_social_source_since_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(
        side_effect=[
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_REDDIT_PAYLOAD),
            _FakeResponse(_STOCKTWITS_PAYLOAD),
        ]
    )
    # Reddit fixture is 2023-11-14; StockTwits is 2024-06-01 — cutoff keeps only StockTwits.
    since = datetime(2024, 1, 1, tzinfo=UTC)

    with patch("quorum.ingestion.social.asyncio.sleep", new=AsyncMock()):
        result = await SocialSource(client=client).fetch("AAPL", since=since)

    assert result.stub is False
    assert len(result.items) == 2
    assert all(item.metadata["platform"] == "stocktwits" for item in result.items)


@pytest.mark.asyncio
async def test_social_source_stub_env(ingestion_stub_env: None) -> None:
    result = await SocialSource().fetch("AAPL")
    assert result.stub is True
    assert all(item.metadata.get("stub") for item in result.items)


@pytest.mark.asyncio
async def test_social_source_network_failure_declines_without_synthetic_posts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D10: live mode never invents "Synthetic Reddit post" evidence."""
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)

    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(side_effect=httpx.ConnectError("network down"))

    with pytest.raises(NoMarketDataError, match="no social posts"):
        await SocialSource(client=client).fetch("AAPL")
