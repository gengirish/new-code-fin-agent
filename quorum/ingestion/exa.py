"""Exa search client + adapters for news headlines and earnings-call transcripts.

Request bodies were verified against the live ``POST /search`` on 2026-11-04. Two
findings shape them: ``category: "financial report"`` returns SEC filings rather
than call transcripts, so transcripts search the default index and validate each
title; and ``numSentences`` / ``highlightsPerUrl`` are deprecated (asking for more
highlights per URL changed nothing), while ``highlights.query`` still steers which
passages come back.

Error mapping follows the other news providers:

* missing key            -> ``VendorNotConfiguredError``
* HTTP 401 / 403         -> ``VendorNotConfiguredError`` (key or plan refused; skip vendor)
* HTTP 429 / local budget -> ``VendorRateLimitError`` (skip to the next vendor)
* anything else non-2xx  -> ``httpx.HTTPStatusError``
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from quorum.config import get_settings
from quorum.ingestion.base import (
    Source,
    SourceItem,
    SourceResult,
    VendorNotConfiguredError,
    VendorRateLimitError,
    ingestion_stub_enabled,
    normalize_ticker,
    raise_for_throttle,
    utc_now,
)
from quorum.ingestion.date_window import is_known_by, parse_as_of
from quorum.ingestion.news_helpers import (
    clean_text,
    extract_domain,
    format_published_at,
    parse_published_at,
    since_passes,
)
from quorum.ingestion.rate_limit import acquire

logger = logging.getLogger(__name__)

EXA_SEARCH_URL = "https://api.exa.ai/search"
_TIMEOUT_SECONDS = 20.0
_RATE_BUCKET = "exa"
_RATE_LIMIT_PER_MINUTE = 60
_NEWS_LOOKBACK_DAYS = 14
# A quarterly call can sit up to ~3 months before the as-of date.
_TRANSCRIPT_LOOKBACK_DAYS = 120
_MAX_SPAN = 255  # evidence.span is String(255)
# Below SEC EDGAR (~0.75): a third-party transcript is a secondary copy of the call.
TRANSCRIPT_AUTHORITY = 0.70
# Tickers a title declares, e.g. "(AAPL)" or "(NYSE: APLE)".
_TITLE_TICKER = re.compile(r"\(\s*(?:[A-Za-z]+\s*:\s*)?([A-Z][A-Z.\-]{0,6})\s*\)")
_CORPORATE_SUFFIX = (
    r"(?:inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|holdings?|group)"
)
# What may directly follow a company name in a transcript title. Without this,
# "Apple" would also match "Apple Hospitality REIT".
_AFTER_COMPANY = (
    r"(?:['’]s)?[\s,:|()\-–—]*"
    r"(?:q[1-4]\b|fy\d*\b|fiscal\b|first\b|second\b|third\b|fourth\b|full\b|earnings\b|conference\b)"
)

RateLimiter = Callable[[str], Awaitable[bool]]


def exa_api_key() -> str | None:
    """EXA_API_KEY from the process env, else from Settings (.env file)."""
    key = os.environ.get("EXA_API_KEY", "").strip() or (get_settings().exa_api_key or "").strip()
    return key or None


async def _default_rate_limiter(bucket: str) -> bool:
    try:
        return await acquire(bucket, limit=_RATE_LIMIT_PER_MINUTE, window_seconds=60)
    except Exception as exc:  # Redis down must not take news offline entirely.
        logger.warning("Exa rate limiter unavailable, proceeding: %s", exc)
        return True


@dataclass
class ExaSearchResponse:
    results: list[dict[str, Any]] = field(default_factory=list)
    cost_usd: float = 0.0


def exa_timestamp(value: datetime) -> str:
    """ISO-8601 UTC with milliseconds, the format shown in Exa's docs."""
    utc = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def search_window(
    *,
    since: datetime | None,
    as_of: date | datetime | None,
    lookback_days: int,
) -> tuple[str, str | None]:
    """(startPublishedDate, endPublishedDate) for a run; end is None for live runs.

    The end bound is inclusive of the whole as-of day, matching ``date_window``.
    """
    as_of_date = parse_as_of(as_of)
    if since is not None:
        start = since
    else:
        anchor = as_of_date or datetime.now(UTC).date()
        start = datetime.combine(anchor - timedelta(days=lookback_days), time.min, tzinfo=UTC)
    end = None
    if as_of_date is not None:
        end = exa_timestamp(datetime.combine(as_of_date, time(23, 59, 59, 999000), tzinfo=UTC))
    return exa_timestamp(start), end


async def exa_search(
    client: httpx.AsyncClient,
    api_key: str | None,
    body: dict[str, Any],
    *,
    symbol: str,
    rate_limiter: RateLimiter | None = None,
) -> ExaSearchResponse:
    """POST /search and return results plus the request's ``costDollars.total``."""
    if not (api_key or "").strip():
        raise VendorNotConfiguredError("EXA_API_KEY is not configured")
    limiter = rate_limiter or _default_rate_limiter
    if not await limiter(_RATE_BUCKET):
        raise VendorRateLimitError(f"Exa local rate budget exhausted for {symbol}")

    response = await client.post(
        EXA_SEARCH_URL,
        json=body,
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        timeout=_TIMEOUT_SECONDS,
    )
    raise_for_throttle(response, vendor="Exa", symbol=symbol)
    if response.status_code in (401, 403):
        raise VendorNotConfiguredError(_refusal_message(response))
    response.raise_for_status()
    payload = response.json()
    results = payload.get("results") if isinstance(payload, dict) else None
    cost = (payload.get("costDollars") or {}).get("total") if isinstance(payload, dict) else 0
    try:
        cost_usd = float(cost or 0.0)
    except (TypeError, ValueError):
        cost_usd = 0.0
    return ExaSearchResponse(results=list(results or []), cost_usd=cost_usd)


def _refusal_message(response: httpx.Response) -> str:
    """Name the refusal: a valid key can still get 403 for a feature off its plan."""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    tag = payload.get("tag") if isinstance(payload, dict) else None
    if tag and tag != "INVALID_API_KEY":
        return f"Exa refused the request (HTTP {response.status_code}, {tag})"
    return f"Exa rejected the API key (HTTP {response.status_code})"


def best_highlights(result: dict[str, Any], limit: int = 2) -> list[str]:
    """Highlights ordered by ``highlightScores`` (desc) when present, cleaned, top ``limit``."""
    highlights = [clean_text(h) for h in result.get("highlights") or []]
    scores = list(result.get("highlightScores") or [])
    scored = [
        (scores[i] if i < len(scores) and isinstance(scores[i], (int, float)) else 0.0, h)
        for i, h in enumerate(highlights)
        if h
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [h for _, h in scored[:limit]]


def _per_result_cost(response: ExaSearchResponse) -> float:
    return round(response.cost_usd / len(response.results), 6) if response.results else 0.0


def _record_spend(spend: dict[str, float] | None, response: ExaSearchResponse) -> None:
    if spend is not None:
        spend["exa"] = round(spend.get("exa", 0.0) + response.cost_usd, 6)


def company_label(ticker: str, company_name: str | None) -> str:
    name = (company_name or "").strip()
    return f"{name} ({ticker})" if name else ticker


async def fetch_exa_news(
    client: httpx.AsyncClient,
    ticker: str,
    api_key: str | None,
    *,
    company_name: str | None = None,
    since: datetime | None = None,
    as_of: date | datetime | None = None,
    max_items: int = 10,
    domains: list[str] | None = None,
    spend: dict[str, float] | None = None,
    rate_limiter: RateLimiter | None = None,
) -> list[dict[str, Any]]:
    """Exa news search shaped like the other providers' article dicts."""
    start, end = search_window(since=since, as_of=as_of, lookback_days=_NEWS_LOOKBACK_DAYS)
    label = company_label(ticker, company_name)
    body: dict[str, Any] = {
        "query": f"{label} stock news",
        "type": "auto",
        "category": "news",
        "numResults": max(1, min(max_items, 100)),
        "startPublishedDate": start,
        "contents": {"highlights": {"query": f"{label} stock"}},
    }
    if end:
        body["endPublishedDate"] = end
    if domains:
        body["includeDomains"] = list(domains)

    response = await exa_search(client, api_key, body, symbol=ticker, rate_limiter=rate_limiter)
    _record_spend(spend, response)
    per_item_cost = _per_result_cost(response)

    articles: list[dict[str, Any]] = []
    for raw in response.results:
        title = clean_text(raw.get("title"))
        url = (raw.get("url") or "").strip()
        if not title and not url:
            continue
        highlights = best_highlights(raw)
        articles.append(
            {
                "title": title or url,
                "description": " … ".join(highlights),
                "url": url,
                "outlet": extract_domain(url) or "Exa",
                "published_at": parse_published_at(raw.get("publishedDate")),
                "source_provider": "exa",
                "guid": raw.get("id") or url or title,
                "highlights": highlights,
                "author": raw.get("author"),
                "vendor_cost_usd": per_item_cost,
            }
        )
    return articles


def is_company_transcript(title: str, ticker: str, company_name: str | None = None) -> bool:
    """Whether a result title is an earnings-call transcript for this company.

    Fails closed: dropping a real transcript loses evidence, but keeping a filing
    or another company's call would attach a false citation to a claim.
    """
    lowered = title.lower()
    # Singular on purpose: "Earnings Call Transcripts" is a listing page, not a call.
    if not re.search(r"\btranscript\b", lowered) or not re.search(r"\b(earnings|call)\b", lowered):
        return False
    declared = [found.replace(".", "-") for found in _TITLE_TICKER.findall(title)]
    if declared:
        return ticker.replace(".", "-") in declared
    # Bare single letters read as ordinary words, so they must be declared above.
    if len(ticker) > 1 and re.search(
        rf"(?<![A-Za-z0-9.&-]){re.escape(ticker)}(?![A-Za-z0-9&-])", title
    ):
        return True
    name = re.sub(rf"[\s,]+{_CORPORATE_SUFFIX}\.?$", "", (company_name or "").strip(), flags=re.I)
    if not name:
        return False
    pattern = rf"\b{re.escape(name)}\b(?:[\s,]+{_CORPORATE_SUFFIX}\.?)*{_AFTER_COMPANY}"
    return re.search(pattern, title, flags=re.I) is not None


class TranscriptsSource(Source):
    """Earnings-call transcripts via Exa, validated by title (see ``is_company_transcript``).

    Never fabricates content: with no key it raises ``VendorNotConfiguredError``
    (the orchestrator records ``vendor_not_configured`` with zero items) and in
    ingestion stub mode it returns an empty, stub-labelled result.
    """

    source_type = "transcripts"

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        rate_limiter: RateLimiter | None = None,
        max_items: int = 3,
    ) -> None:
        self._client = client
        self._rate_limiter = rate_limiter
        self._max_items = max_items

    async def fetch(
        self,
        ticker: str,
        *,
        since: datetime | None = None,
        as_of: date | datetime | None = None,
        company_name: str | None = None,
    ) -> SourceResult:
        symbol = normalize_ticker(ticker)
        if ingestion_stub_enabled():
            return SourceResult(
                items=[], fetched_at=utc_now(), source_type=self.source_type, stub=True
            )
        api_key = exa_api_key()
        if api_key is None:
            raise VendorNotConfiguredError("EXA_API_KEY is not configured (transcripts)")

        start, end = search_window(
            since=since, as_of=as_of, lookback_days=_TRANSCRIPT_LOOKBACK_DAYS
        )
        name = (company_name or "").strip()
        body: dict[str, Any] = {
            "query": f"{name} {symbol} earnings call transcript".strip(),
            "type": "auto",
            "numResults": self._max_items,
            "startPublishedDate": start,
            "contents": {
                "highlights": {"query": "guidance outlook forecast analyst Q&A questions"}
            },
        }
        if end:
            body["endPublishedDate"] = end

        client = self._client or httpx.AsyncClient(timeout=_TIMEOUT_SECONDS)
        try:
            response = await exa_search(
                client, api_key, body, symbol=symbol, rate_limiter=self._rate_limiter
            )
        finally:
            if self._client is None:
                await client.aclose()

        as_of_date = parse_as_of(as_of)
        per_item_cost = _per_result_cost(response)
        items: list[SourceItem] = []
        for raw in response.results:
            published = parse_published_at(raw.get("publishedDate"))
            published_at = format_published_at(published)
            if not since_passes(published, since) or not is_known_by(published_at, as_of_date):
                continue
            if not is_company_transcript(clean_text(raw.get("title")), symbol, name):
                logger.info("Dropping non-transcript Exa result for %s: %s", symbol, raw.get("url"))
                continue
            items.append(_transcript_item(symbol, raw, published_at, per_item_cost))
        return SourceResult(
            items=items,
            fetched_at=utc_now(),
            source_type=self.source_type,
            stub=False,
            vendor_cost_usd=response.cost_usd,
        )


def _transcript_item(
    ticker: str, raw: dict[str, Any], published_at: str, cost: float
) -> SourceItem:
    url = (raw.get("url") or "").strip()
    title = clean_text(raw.get("title")) or f"{ticker} earnings call transcript"
    outlet = extract_domain(url) or "Exa"
    highlights = best_highlights(raw, limit=5)
    guid = str(raw.get("id") or url or title)
    content = title if not highlights else f"{title}. " + " … ".join(highlights)
    return SourceItem(
        source_ref=f"transcript:exa:{ticker}:{quote(guid, safe='')[:80]}",
        span=f"{outlet} · {published_at or 'undated'}"[:_MAX_SPAN],
        content=content,
        metadata={
            "ticker": ticker,
            "title": title,
            "url": url,
            "outlet": outlet,
            "published_at": published_at,
            "source_provider": "exa",
            "document_type": "earnings_call_transcript",
            "authority_score": TRANSCRIPT_AUTHORITY,
            "highlights": highlights,
            "vendor_cost_usd": cost,
        },
    )
