"""Financial news ingestion — Exa (when keyed), NewsAPI, NewsData.io, and RSS fallbacks."""

from __future__ import annotations

import logging
import os
from datetime import date, datetime
from typing import Any
from urllib.parse import quote

import httpx

from quorum.config import get_settings
from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceItem,
    SourceResult,
    VendorNotConfiguredError,
    VendorRateLimitError,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    utc_now,
)
from quorum.ingestion.date_window import is_known_by, parse_as_of
from quorum.ingestion.exa import exa_api_key
from quorum.ingestion.news_helpers import (
    authority_score_for_url,
    clean_text,
    dedupe_articles,
    format_published_at,
    parse_published_at,
    since_passes,
)
from quorum.ingestion.news_providers import fetch_with_fallback

logger = logging.getLogger(__name__)

_USER_AGENT = "Quorum/0.1 (research ingestion; contact@quorum.local)"
_TIMEOUT_SECONDS = 15.0
_MAX_ITEMS = 10
_MAX_SPAN = 255  # evidence.span is String(255)


def _news_api_key() -> str | None:
    key = os.environ.get("NEWS_API_KEY", "").strip()
    return key or None


def _newsdata_api_key() -> str | None:
    key = os.environ.get("NEWSDATA_API_KEY", "").strip()
    return key or None


class NewsSource(Source):
    """Fetch ticker-related financial headlines with ordered provider fallback."""

    source_type = "news"

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client
        self._owns_client = client is None

    async def fetch(
        self,
        ticker: str,
        *,
        since: datetime | None = None,
        as_of: date | datetime | None = None,
        company_name: str | None = None,
    ) -> SourceResult:
        symbol = normalize_ticker(ticker)
        as_of_date = parse_as_of(as_of)
        spend: dict[str, float] = {}
        if ingestion_stub_enabled():
            return self._stub_result(symbol)

        client = self._client or httpx.AsyncClient(
            timeout=_TIMEOUT_SECONDS,
            headers={"User-Agent": _USER_AGENT},
        )
        try:
            articles, _provider = await fetch_with_fallback(
                client,
                symbol,
                news_api_key=_news_api_key(),
                newsdata_api_key=_newsdata_api_key(),
                since=since,
                max_items=_MAX_ITEMS,
                exa_api_key=exa_api_key(),
                as_of=as_of_date,
                company_name=company_name,
                exa_domains=get_settings().exa_news_domain_list,
                spend=spend,
            )
            items = self._normalize_articles(symbol, articles, since=since, as_of=as_of_date)
            if not items:
                raise NoMarketDataError(
                    ticker,
                    symbol,
                    "no usable headlines",
                    vendor_cost_usd=round(sum(spend.values()), 6),
                )
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
                vendor_cost_usd=round(sum(spend.values()), 6),
            )
        # Live mode never fabricates headlines. Every provider empty -> decline with
        # "no data" (spend still metered); a transport fault propagates for retry.
        except NoMarketDataError as exc:
            logger.warning("News returned no usable headlines for %s: %s", symbol, exc)
            exc.vendor_cost_usd = round(sum(spend.values()), 6)
            raise
        except (
            httpx.HTTPError,
            httpx.TimeoutException,
            VendorRateLimitError,
            VendorNotConfiguredError,
        ) as exc:
            logger.warning("News fetch failed for %s: %s", symbol, exc)
            raise
        finally:
            if self._owns_client and self._client is None:
                await client.aclose()

    def _normalize_articles(
        self,
        ticker: str,
        articles: list[dict[str, Any]],
        *,
        since: datetime | None,
        as_of: date | None = None,
    ) -> list[SourceItem]:
        filtered = [
            article
            for article in dedupe_articles(articles)
            if since_passes(article.get("published_at"), since)
            and is_known_by(article.get("published_at"), as_of)
        ][:_MAX_ITEMS]

        items: list[SourceItem] = []
        for index, article in enumerate(filtered):
            title = clean_text(article.get("title")) or f"Headline {index + 1}"
            description = clean_text(article.get("description"))
            url = (article.get("url") or "").strip()
            outlet = article.get("outlet") or "Unknown outlet"
            source_provider = article.get("source_provider") or "unknown"
            published = article.get("published_at")
            if not isinstance(published, datetime):
                published = parse_published_at(article.get("published_at_raw") or published)
            published_at = format_published_at(published)
            guid = (article.get("guid") or url or title).strip()

            slug = quote(guid, safe="")[:80]
            source_ref = f"news:{source_provider}:{ticker}:{slug}"
            span = f"{outlet} · {published_at or 'undated'}"[:_MAX_SPAN]
            content = title
            if description and description not in title:
                content = f"{title}. {description}"

            metadata: dict[str, Any] = {
                "ticker": ticker,
                "title": title,
                "url": url,
                "outlet": outlet,
                "published_at": published_at,
                "source_provider": source_provider,
                "authority_score": authority_score_for_url(url, outlet),
            }
            for extra in ("highlights", "author", "vendor_cost_usd"):
                if article.get(extra) is not None:
                    metadata[extra] = article[extra]
            items.append(
                SourceItem(source_ref=source_ref, span=span, content=content, metadata=metadata)
            )
        return items

    def _stub_result(
        self,
        ticker: str,
        *,
        reason: str = "QUORUM_INGESTION_STUB",
        spend: dict[str, float] | None = None,
    ) -> SourceResult:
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
                        "outlet": "stub_feed",
                        "published_at": f"2024-{(seed % 12) + 1:02d}-{(index + 1):02d}T12:00:00Z",
                        "source_provider": "stub",
                        "authority_score": 0.0,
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
            # A paid provider may have been charged even though nothing survived.
            vendor_cost_usd=round(sum((spend or {}).values()), 6),
        )
