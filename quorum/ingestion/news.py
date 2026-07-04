"""Financial news ingestion via public RSS feeds."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from html import unescape
from typing import Any
from urllib.parse import quote

import httpx

from quorum.ingestion.base import (
    Source,
    SourceItem,
    SourceResult,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    utc_now,
)

logger = logging.getLogger(__name__)

_YAHOO_HEADLINE_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline"
_USER_AGENT = "Quorum/0.1 (research ingestion; contact@quorum.local)"
_TIMEOUT_SECONDS = 15.0
_MAX_ITEMS = 10
_TAG_RE = re.compile(r"<[^>]+>")


class NewsSource(Source):
    """Fetch ticker-related financial headlines from public RSS feeds."""

    source_type = "news"

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client
        self._owns_client = client is None

    async def fetch(
        self,
        ticker: str,
        *,
        since: datetime | None = None,
    ) -> SourceResult:
        symbol = normalize_ticker(ticker)
        if ingestion_stub_enabled():
            return self._stub_result(symbol)

        client = self._client or httpx.AsyncClient(
            timeout=_TIMEOUT_SECONDS,
            headers={"User-Agent": _USER_AGENT},
        )
        try:
            articles = await self._fetch_yahoo_headlines(client, symbol)
            items = self._normalize_articles(symbol, articles, since=since)
            if not items:
                return self._stub_result(symbol, reason="no_headlines")
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
            )
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            logger.warning("News fetch failed for %s, using stub: %s", symbol, exc)
            return self._stub_result(symbol, reason="network_unavailable")
        finally:
            if self._owns_client and self._client is None:
                await client.aclose()

    async def _fetch_yahoo_headlines(
        self,
        client: httpx.AsyncClient,
        ticker: str,
    ) -> list[dict[str, Any]]:
        response = await client.get(
            _YAHOO_HEADLINE_RSS,
            params={"s": ticker, "region": "US", "lang": "en-US"},
        )
        response.raise_for_status()
        return self._parse_rss(response.text)

    @staticmethod
    def _parse_rss(xml_text: str) -> list[dict[str, Any]]:
        root = ET.fromstring(xml_text)
        channel = root.find("channel")
        if channel is None:
            return []

        feed_title = (channel.findtext("title") or "RSS").strip()
        articles: list[dict[str, Any]] = []
        for item in channel.findall("item")[:_MAX_ITEMS]:
            title = NewsSource._clean_text(item.findtext("title"))
            link = (item.findtext("link") or "").strip()
            description = NewsSource._clean_text(item.findtext("description"))
            pub_date = (item.findtext("pubDate") or "").strip()
            guid = (item.findtext("guid") or link or title).strip()
            articles.append(
                {
                    "title": title,
                    "link": link,
                    "description": description,
                    "published_at": pub_date,
                    "guid": guid,
                    "source": feed_title,
                }
            )
        return articles

    @staticmethod
    def _clean_text(value: str | None) -> str:
        if not value:
            return ""
        text = unescape(value)
        text = _TAG_RE.sub("", text)
        return re.sub(r"\s+", " ", text).strip()

    def _normalize_articles(
        self,
        ticker: str,
        articles: list[dict[str, Any]],
        *,
        since: datetime | None,
    ) -> list[SourceItem]:
        items: list[SourceItem] = []
        for index, article in enumerate(articles):
            title = article.get("title") or f"Headline {index + 1}"
            description = article.get("description") or ""
            link = article.get("link") or ""
            published_at = article.get("published_at") or ""
            guid = article.get("guid") or link or f"{ticker}-{index}"
            source_name = article.get("source") or "Yahoo Finance"

            slug = quote(guid, safe="")[:80]
            source_ref = f"news:yahoo:{ticker}:{slug}"
            span = f"{source_name} · {published_at or 'undated'}"
            content = title
            if description and description not in title:
                content = f"{title}. {description}"

            items.append(
                SourceItem(
                    source_ref=source_ref,
                    span=span,
                    content=content,
                    metadata={
                        "ticker": ticker,
                        "title": title,
                        "url": link,
                        "published_at": published_at,
                        "source": source_name,
                        "feed": "yahoo_finance_headlines",
                    },
                )
            )
        return items[:_MAX_ITEMS]

    def _stub_result(self, ticker: str, *, reason: str = "QUORUM_INGESTION_STUB") -> SourceResult:
        seed = deterministic_seed(ticker)
        headlines = [
            f"{ticker} beats revenue expectations in latest quarter",
            f"Analysts revise {ticker} price target after product launch",
            f"{ticker} faces regulatory scrutiny amid sector rotation",
        ]
        items: list[SourceItem] = []
        for index, headline in enumerate(headlines):
            items.append(
                SourceItem(
                    source_ref=f"news:stub:{ticker}:{index}",
                    span=f"Stub financial news · item {index + 1}",
                    content=f"[STUB] {headline}. Synthetic headline for Phase 2 development.",
                    metadata={
                        "ticker": ticker,
                        "title": headline,
                        "url": f"https://example.com/news/{ticker.lower()}/{index}",
                        "published_at": f"2024-{(seed % 12) + 1:02d}-{(index + 1):02d}T12:00:00Z",
                        "source": "stub_feed",
                        "stub": True,
                        "stub_reason": reason,
                    },
                )
            )
        return SourceResult(
            items=items,
            fetched_at=utc_now(),
            source_type=self.source_type,
            stub=True,
        )
