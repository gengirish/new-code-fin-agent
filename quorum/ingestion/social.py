"""Social sentiment ingestion — Reddit and StockTwits public APIs."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceError,
    SourceItem,
    SourceResult,
    VendorRateLimitError,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    raise_for_throttle,
    utc_now,
)

logger = logging.getLogger(__name__)

_REDDIT_SEARCH_URL = "https://www.reddit.com/r/{sub}/search.json"
_STOCKTWITS_STREAM_URL = "https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json"
_USER_AGENT = "Quorum/0.1 (research ingestion; contact@quorum.local)"
_TIMEOUT_SECONDS = 8.0
_REDDIT_SUBREDDITS = ("wallstreetbets", "stocks", "investing")
_REDDIT_LIMIT = 15
_STOCKTWITS_LIMIT = 20
_EXCERPT_LEN = 240


class SocialVendorsUnavailableError(SourceError):
    """No social vendor could be reached: every request failed or was refused.

    Distinct from ``NoMarketDataError`` ("the vendors answered and had no posts"),
    so a blocked vendor shows up as an unavailable source and the run is marked
    degraded instead of passing as live with nothing to say.
    """


def _excerpt(text: str, max_len: int = _EXCERPT_LEN) -> str:
    cleaned = (text or "").replace("\n", " ").strip()
    return cleaned[:max_len] + "..." if len(cleaned) > max_len else cleaned


def _failure_detail(exc: BaseException) -> str:
    """Short, stable reason for a failed vendor call (status code, or exception type)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, VendorRateLimitError):
        return "rate limited"
    return type(exc).__name__


def _utc_from_unix(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _parse_datetime(value: str | int | float | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        return _utc_from_unix(value)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


def _since_passes(created: datetime | None, since: datetime | None) -> bool:
    if since is None or created is None:
        return True
    since_utc = since if since.tzinfo else since.replace(tzinfo=UTC)
    return created >= since_utc


async def _fetch_reddit_subreddit(
    client: httpx.AsyncClient,
    ticker: str,
    subreddit: str,
    limit: int,
    failures: list[str] | None = None,
) -> list[dict[str, Any]]:
    params = {
        "q": ticker,
        "restrict_sr": "on",
        "sort": "new",
        "t": "week",
        "limit": limit,
    }
    try:
        response = await client.get(
            _REDDIT_SEARCH_URL.format(sub=subreddit),
            params=params,
        )
        raise_for_throttle(response, vendor=f"Reddit r/{subreddit}", symbol=ticker)
        response.raise_for_status()
        payload = response.json()
    # A throttled or broken subreddit gets the same reaction as a broken one:
    # contribute nothing and let the next subreddit run.
    except (httpx.HTTPError, httpx.TimeoutException, ValueError, SourceError) as exc:
        logger.warning("Reddit fetch failed for r/%s · %s: %s", subreddit, ticker, exc)
        if failures is not None:
            failures.append(f"Reddit r/{subreddit}: {_failure_detail(exc)}")
        return []

    children = (payload.get("data") or {}).get("children") or []
    posts: list[dict[str, Any]] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        data = child.get("data") or {}
        post_id = str(data.get("id") or data.get("name") or "")
        created = _utc_from_unix(data.get("created_utc"))
        posts.append(
            {
                "post_id": post_id or f"reddit-{data.get('created_utc')}",
                "title": (data.get("title") or "").replace("\n", " ").strip(),
                "subreddit": data.get("subreddit") or subreddit,
                "score": data.get("score", 0),
                "created_utc": data.get("created_utc"),
                "created_at": created.isoformat() if created else None,
                "url": data.get("url") or "",
                "selftext_excerpt": _excerpt(data.get("selftext") or ""),
            }
        )
    return posts


async def fetch_reddit_posts(
    client: httpx.AsyncClient,
    ticker: str,
    *,
    limit: int = _REDDIT_LIMIT,
    failures: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Recent posts about ``ticker``; a failed subreddit adds a line to ``failures``."""
    if not ticker:
        return []

    posts: list[dict[str, Any]] = []
    per_sub = max(1, limit // len(_REDDIT_SUBREDDITS) + 1)
    for index, subreddit in enumerate(_REDDIT_SUBREDDITS):
        if len(posts) >= limit:
            break
        if index > 0:
            await asyncio.sleep(0.4)
        posts.extend(await _fetch_reddit_subreddit(client, ticker, subreddit, per_sub, failures))
    return posts[:limit]


async def fetch_stocktwits_messages(
    client: httpx.AsyncClient,
    ticker: str,
    *,
    limit: int = _STOCKTWITS_LIMIT,
    failures: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Recent messages about ``ticker``; a failed request adds a line to ``failures``.

    An empty stream is an answer, not a failure.
    """
    if not ticker:
        return []

    url = _STOCKTWITS_STREAM_URL.format(ticker=ticker.upper())
    try:
        response = await client.get(url)
        raise_for_throttle(response, vendor="StockTwits", symbol=ticker)
        response.raise_for_status()
        data = response.json()
        messages = data.get("messages", []) if isinstance(data, dict) else []
        if not isinstance(messages, list) or not messages:
            raise NoMarketDataError(ticker, ticker.upper(), "empty StockTwits stream")
    # StockTwits is one of two social vendors; its failure must not sink the
    # other, so it degrades to no posts and Reddit still contributes.
    except (httpx.HTTPError, httpx.TimeoutException, ValueError, SourceError) as exc:
        logger.warning("StockTwits fetch failed for %s: %s", ticker, exc)
        if failures is not None and not isinstance(exc, NoMarketDataError):
            failures.append(f"StockTwits: {_failure_detail(exc)}")
        return []

    out: list[dict[str, Any]] = []
    for message in messages[:limit]:
        if not isinstance(message, dict):
            continue
        user = message.get("user") or {}
        entities = message.get("entities") or {}
        sentiment_obj = entities.get("sentiment") or {}
        sentiment = sentiment_obj.get("basic") if isinstance(sentiment_obj, dict) else None
        if sentiment not in ("Bullish", "Bearish"):
            sentiment = None
        out.append(
            {
                "post_id": str(message.get("id") or ""),
                "body": _excerpt(message.get("body") or "", max_len=280),
                "sentiment": sentiment,
                "created_at": message.get("created_at", ""),
                "username": user.get("username", "?") if isinstance(user, dict) else "?",
            }
        )
    return out


class SocialSource(Source):
    """Fetch ticker-related social posts from Reddit and StockTwits."""

    source_type = "social"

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
            headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
        )
        try:
            failures: list[str] = []
            reddit_posts, stocktwits_messages = await asyncio.gather(
                fetch_reddit_posts(client, symbol, failures=failures),
                fetch_stocktwits_messages(client, symbol, failures=failures),
            )
            items = self._normalize_posts(symbol, reddit_posts, since=since)
            items.extend(self._normalize_messages(symbol, stocktwits_messages, since=since))
            if not items and len(failures) == len(_REDDIT_SUBREDDITS) + 1:
                # Nobody answered: an outage, not a quiet ticker.
                msg = f"social vendors unreachable for {symbol}: " + "; ".join(failures)
                raise SocialVendorsUnavailableError(msg)
            if not items:
                # No posts is common (most NSE names): decline, never synthesise posts.
                raise NoMarketDataError(ticker, symbol, "no social posts")
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
            )
        except (httpx.HTTPError, httpx.TimeoutException, SourceError) as exc:
            logger.warning("Social fetch failed for %s: %s", symbol, exc)
            raise
        finally:
            if self._owns_client and self._client is None:
                await client.aclose()

    def _normalize_posts(
        self,
        ticker: str,
        posts: list[dict[str, Any]],
        *,
        since: datetime | None,
    ) -> list[SourceItem]:
        items: list[SourceItem] = []
        for post in posts:
            created = _parse_datetime(post.get("created_at") or post.get("created_utc"))
            if not _since_passes(created, since):
                continue
            subreddit = post.get("subreddit") or "unknown"
            post_id = post.get("post_id") or "unknown"
            score = post.get("score", 0)
            title = post.get("title") or f"Discussion about {ticker}"
            excerpt = post.get("selftext_excerpt") or ""
            content = f"{title}. {excerpt}".strip(". ")
            items.append(
                SourceItem(
                    source_ref=f"reddit:{subreddit}:{post_id}",
                    span=f"Reddit r/{subreddit} · score {score}",
                    content=content,
                    metadata={
                        "platform": "reddit",
                        "ticker": ticker,
                        "post_id": post_id,
                        "subreddit": subreddit,
                        "title": title,
                        "score": score,
                        "created_utc": post.get("created_utc"),
                        "created_at": post.get("created_at"),
                        "posted_at": post.get("created_at"),
                        "url": post.get("url") or "",
                        "selftext_excerpt": excerpt,
                        "stub": False,
                    },
                )
            )
        return items

    def _normalize_messages(
        self,
        ticker: str,
        messages: list[dict[str, Any]],
        *,
        since: datetime | None,
    ) -> list[SourceItem]:
        items: list[SourceItem] = []
        for message in messages:
            created = _parse_datetime(message.get("created_at"))
            if not _since_passes(created, since):
                continue
            post_id = message.get("post_id") or "unknown"
            sentiment = message.get("sentiment")
            body = message.get("body") or ""
            items.append(
                SourceItem(
                    source_ref=f"stocktwits:{ticker}:{post_id}",
                    span=f"StockTwits · {sentiment or 'neutral'}",
                    content=body,
                    metadata={
                        "platform": "stocktwits",
                        "ticker": ticker,
                        "post_id": post_id,
                        "body": body,
                        "sentiment": sentiment,
                        "created_at": message.get("created_at"),
                        "posted_at": message.get("created_at"),
                        "username": message.get("username"),
                        "stub": False,
                    },
                )
            )
        return items

    def _stub_result(self, ticker: str, *, reason: str = "QUORUM_INGESTION_STUB") -> SourceResult:
        seed = deterministic_seed(ticker)
        items: list[SourceItem] = []

        for index, subreddit in enumerate(_REDDIT_SUBREDDITS):
            score = (seed + index * 17) % 500
            post_id = f"stub{seed + index:06d}"
            title = f"[STUB] Discussion thread about {ticker} in r/{subreddit}"
            excerpt = (
                f"Synthetic Reddit post mentioning {ticker}. "
                f"Score {score}. Stub social data ({reason})."
            )
            items.append(
                SourceItem(
                    source_ref=f"reddit:{subreddit}:{post_id}",
                    span=f"Reddit r/{subreddit} · score {score} · STUB",
                    content=f"{title}. {excerpt}",
                    metadata={
                        "platform": "reddit",
                        "ticker": ticker,
                        "post_id": post_id,
                        "subreddit": subreddit,
                        "title": title,
                        "score": score,
                        "created_utc": 1_700_000_000 + seed + index,
                        "created_at": datetime.fromtimestamp(
                            1_700_000_000 + seed + index, tz=UTC
                        ).isoformat(),
                        "posted_at": datetime.fromtimestamp(
                            1_700_000_000 + seed + index, tz=UTC
                        ).isoformat(),
                        "url": f"https://reddit.com/r/{subreddit}/comments/{post_id}",
                        "selftext_excerpt": excerpt,
                        "stub": True,
                        "stub_reason": reason,
                    },
                )
            )

        sentiments = ("Bullish", "Bearish", None)
        for index in range(3):
            sentiment = sentiments[(seed + index) % len(sentiments)]
            message_id = seed * 10 + index
            tone = "strong" if sentiment == "Bullish" else "mixed"
            body = (
                f"[STUB] ${ticker} momentum looks {tone} "
                f"heading into earnings. Stub message ({reason})."
            )
            items.append(
                SourceItem(
                    source_ref=f"stocktwits:{ticker}:{message_id}",
                    span=f"StockTwits · {sentiment or 'neutral'} · STUB",
                    content=body,
                    metadata={
                        "platform": "stocktwits",
                        "ticker": ticker,
                        "post_id": str(message_id),
                        "body": body,
                        "sentiment": sentiment,
                        "created_at": f"2024-{(seed % 12) + 1:02d}-{(index + 5):02d}T15:30:00Z",
                        "posted_at": f"2024-{(seed % 12) + 1:02d}-{(index + 5):02d}T15:30:00Z",
                        "username": f"stub_user_{(seed + index) % 1000}",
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
