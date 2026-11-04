"""Async fetchers for NewsAPI, NewsData.io, and RSS headline feeds."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import date, datetime
from typing import Any

import httpx

from quorum.ingestion.base import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorRateLimitError,
    raise_for_throttle,
)
from quorum.ingestion.date_window import is_known_by, parse_as_of
from quorum.ingestion.exa import fetch_exa_news
from quorum.ingestion.news_helpers import (
    article_mentions_ticker,
    clean_text,
    dedupe_articles,
    parse_published_at,
    since_passes,
)

logger = logging.getLogger(__name__)

_NEWSAPI_URL = "https://newsapi.org/v2/top-headlines"
_NEWSDATA_URL = "https://newsdata.io/api/1/news"
_YAHOO_HEADLINE_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline"
_REUTERS_BUSINESS_RSS = "https://feeds.reuters.com/reuters/businessNews"
_AP_BUSINESS_RSS = "https://feeds.apnews.com/rss/apf-business"
_RSS_FEEDS: tuple[tuple[str, str, bool], ...] = (
    ("yahoo_rss", _YAHOO_HEADLINE_RSS, True),
    ("reuters_rss", _REUTERS_BUSINESS_RSS, False),
    ("ap_rss", _AP_BUSINESS_RSS, False),
)

# Documented NewsAPI/NewsData error codes, grouped by the reaction they warrant.
_NEWS_THROTTLE_CODES = frozenset({"ratelimited", "toomanyrequests", "ratelimitexceeded"})
_NEWS_AUTH_CODES = frozenset(
    {
        "apikeymissing",
        "apikeyinvalid",
        "apikeydisabled",
        "apikeyexhausted",
        "unauthorized",
        "unsupportedparameter",
    }
)


def _raise_for_news_payload(payload: dict[str, Any], *, provider: str) -> None:
    """Translate a 200-OK error envelope into the typed vendor error."""
    results = payload.get("results")
    envelope = results if isinstance(results, dict) else {}
    code = str(payload.get("code") or envelope.get("code") or "").lower()
    message = str(payload.get("message") or envelope.get("message") or f"{provider} error")
    if code in _NEWS_THROTTLE_CODES:
        raise VendorRateLimitError(f"{provider} throttled: {message}")
    if code in _NEWS_AUTH_CODES:
        raise VendorNotConfiguredError(f"{provider} rejected the API key: {message}")
    raise httpx.HTTPError(message)


async def fetch_newsapi_articles(
    client: httpx.AsyncClient,
    ticker: str,
    api_key: str,
    *,
    page_size: int = 10,
) -> list[dict[str, Any]]:
    if not (api_key or "").strip():
        raise VendorNotConfiguredError("NEWS_API_KEY is not configured")
    params: dict[str, str | int] = {
        "apiKey": api_key,
        "q": ticker,
        "language": "en",
        "category": "business",
        "pageSize": page_size,
    }
    response = await client.get(_NEWSAPI_URL, params=params)
    raise_for_throttle(response, vendor="NewsAPI", symbol=ticker)
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != "ok":
        _raise_for_news_payload(payload, provider="NewsAPI")

    articles: list[dict[str, Any]] = []
    for raw in payload.get("articles", []):
        title = clean_text(raw.get("title"))
        if not title or title.lower() == "[removed]":
            continue
        url = (raw.get("url") or "").strip()
        outlet = (raw.get("source") or {}).get("name") or "NewsAPI"
        published = parse_published_at(raw.get("publishedAt"))
        articles.append(
            {
                "title": title,
                "description": clean_text(raw.get("description")),
                "url": url,
                "outlet": outlet,
                "published_at": published,
                "source_provider": "newsapi",
                "guid": url or title,
            }
        )
    return articles


async def fetch_newsdata_articles(
    client: httpx.AsyncClient,
    ticker: str,
    api_key: str,
    *,
    page_size: int = 10,
) -> list[dict[str, Any]]:
    if not (api_key or "").strip():
        raise VendorNotConfiguredError("NEWSDATA_API_KEY is not configured")
    params: dict[str, str | int] = {
        "apikey": api_key,
        "q": ticker,
        "language": "en",
        "country": "us",
        "category": "business",
        "size": min(page_size, 10),
    }
    response = await client.get(_NEWSDATA_URL, params=params)
    raise_for_throttle(response, vendor="NewsData.io", symbol=ticker)
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != "success":
        _raise_for_news_payload(payload, provider="NewsData.io")

    articles: list[dict[str, Any]] = []
    for raw in payload.get("results", []):
        title = clean_text(raw.get("title"))
        if not title:
            continue
        url = (raw.get("link") or "").strip()
        outlet = raw.get("source_id") or raw.get("source_name") or "NewsData"
        published = parse_published_at(raw.get("pubDate"))
        articles.append(
            {
                "title": title,
                "description": clean_text(raw.get("description")),
                "url": url,
                "outlet": str(outlet),
                "published_at": published,
                "source_provider": "newsdata",
                "guid": url or title,
            }
        )
    return articles


def parse_rss_items(
    xml_text: str,
    *,
    source_provider: str,
    feed_title: str = "RSS",
) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return []

    channel_title = (channel.findtext("title") or feed_title).strip()
    articles: list[dict[str, Any]] = []
    for item in channel.findall("item"):
        title = clean_text(item.findtext("title"))
        if not title:
            continue
        link = (item.findtext("link") or "").strip()
        description = clean_text(item.findtext("description"))
        pub_date_raw = (item.findtext("pubDate") or "").strip()
        guid = (item.findtext("guid") or link or title).strip()
        published = parse_published_at(pub_date_raw)
        articles.append(
            {
                "title": title,
                "description": description,
                "url": link,
                "outlet": channel_title,
                "published_at": published,
                "published_at_raw": pub_date_raw,
                "source_provider": source_provider,
                "guid": guid,
            }
        )
    return articles


async def _fetch_rss_feed(
    client: httpx.AsyncClient,
    url: str,
    *,
    source_provider: str,
    ticker: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] | None = None
    if ticker and "finance.yahoo.com" in url:
        params = {"s": ticker, "region": "US", "lang": "en-US"}
    response = await client.get(url, params=params)
    raise_for_throttle(response, vendor=f"{source_provider} feed", symbol=ticker)
    response.raise_for_status()
    return parse_rss_items(response.text, source_provider=source_provider)


async def fetch_rss_bundle(
    client: httpx.AsyncClient,
    ticker: str,
    *,
    max_items: int = 10,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    for provider, feed_url, ticker_specific in _RSS_FEEDS:
        try:
            batch = await _fetch_rss_feed(
                client,
                feed_url,
                source_provider=provider,
                ticker=ticker if ticker_specific else None,
            )
            batch = [a for a in batch if article_mentions_ticker(a, ticker)]
            collected.extend(batch)
        except (
            httpx.HTTPError,
            httpx.TimeoutException,
            ET.ParseError,
            VendorRateLimitError,
        ) as exc:
            logger.warning("RSS fetch failed for %s (%s): %s", provider, feed_url, exc)
            continue

    return dedupe_articles(collected)[:max_items]


async def fetch_with_fallback(
    client: httpx.AsyncClient,
    ticker: str,
    *,
    news_api_key: str | None,
    newsdata_api_key: str | None,
    since: datetime | None = None,
    max_items: int = 10,
    exa_api_key: str | None = None,
    as_of: date | datetime | None = None,
    company_name: str | None = None,
    exa_domains: list[str] | None = None,
    spend: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Try Exa → NewsAPI → NewsData → RSS bundle; return articles and winning provider.

    Exa runs first only when keyed: it is the one provider that honours an upper
    date bound, so a past-dated run gets point-in-time headlines. Every provider's
    output is trimmed to ``[since, as_of]`` before it can win. Paid spend is added
    to ``spend`` (keyed by provider) even when that provider's articles lose.
    """
    as_of_date = parse_as_of(as_of)
    providers: list[tuple[str, Any]] = []
    if exa_api_key:
        providers.append(
            (
                "exa",
                lambda: fetch_exa_news(
                    client,
                    ticker,
                    exa_api_key,
                    company_name=company_name,
                    since=since,
                    as_of=as_of_date,
                    max_items=max_items,
                    domains=exa_domains,
                    spend=spend,
                ),
            )
        )
    if news_api_key:
        providers.append(
            (
                "newsapi",
                lambda: fetch_newsapi_articles(client, ticker, news_api_key, page_size=max_items),
            )
        )
    if newsdata_api_key:
        providers.append(
            (
                "newsdata",
                lambda: fetch_newsdata_articles(
                    client, ticker, newsdata_api_key, page_size=max_items
                ),
            )
        )
    providers.append(("rss", lambda: fetch_rss_bundle(client, ticker, max_items=max_items)))

    for provider_name, fetch_fn in providers:
        try:
            articles = await fetch_fn()
            filtered = [
                article
                for article in articles
                if since_passes(article.get("published_at"), since)
                and is_known_by(article.get("published_at"), as_of_date)
            ]
            if filtered:
                return dedupe_articles(filtered)[:max_items], provider_name
        # Throttled and unconfigured vendors get the same reaction as a broken
        # one: skip to the next provider in the chain.
        except (
            httpx.HTTPError,
            httpx.TimeoutException,
            VendorRateLimitError,
            VendorNotConfiguredError,
        ) as exc:
            logger.warning("News provider %s failed for %s: %s", provider_name, ticker, exc)
            continue

    raise NoMarketDataError(ticker, ticker, "no provider in the chain returned headlines")
