"""Unified market data adapter for analyst agents — JSON-safe OHLCV, fundamentals, news."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from quorum.config import Settings, get_settings
from quorum.infra.redis_client import get_redis
from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceResult,
    VendorNotConfiguredError,
    VendorRateLimitError,
    ingestion_stub_enabled,
    normalize_ticker,
    utc_now,
)
from quorum.ingestion.cache import RedisCache
from quorum.ingestion.indicators import (
    build_verified_market_snapshot,
    format_indicator_guidance,
)
from quorum.ingestion.news import NewsSource
from quorum.ingestion.ohlcv import (
    df_to_ohlcv_records,
    fetch_yfinance_technical,
    pandas_json_safe,
    stub_technical,
)
from quorum.ingestion.payloads import (
    articles_from_news,
    empty_technical,
    fundamentals_from_sources,
    headline_tone_summary,
    lookback_as_of,
    social_summary,
)
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_TTL = 3600
_ADAPTER_PREFIX = "adapter"
_CACHE_UNSET = object()


async def _fetch_or_empty(source: Source, symbol: str) -> SourceResult:
    """``source.fetch`` that turns a live-mode decline into an empty result.

    Live sources raise rather than fabricate; the analyst payloads below treat
    "no rows" as "no evidence", so an empty result is the honest translation.
    """
    try:
        return await source.fetch(symbol)
    except Exception as exc:
        logger.warning("%s returned no data for %s: %s", source.source_type, symbol, exc)
        return SourceResult(items=[], fetched_at=utc_now(), source_type=source.source_type)


def _cache_date(value: str | None = None) -> str:
    if value:
        return value[:10]
    return RedisCache.cache_date()


class MarketDataAdapter:
    """Thin async layer over Quorum Source implementations with Redis TTL cache."""

    def __init__(
        self,
        *,
        cache: RedisCache | None | object = _CACHE_UNSET,
        settings: Settings | None = None,
        yahoo: YahooFinanceSource | None = None,
        sec: SECEdgarSource | None = None,
        news: NewsSource | None = None,
        social: SocialSource | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._cache_setting = cache
        self._yahoo = yahoo or YahooFinanceSource()
        self._sec = sec or SECEdgarSource()
        self._news = news or NewsSource()
        self._social = social or SocialSource()

    def _redis_cache(self) -> RedisCache | None:
        if self._cache_setting is not _CACHE_UNSET:
            return self._cache_setting  # type: ignore[return-value]
        try:
            return RedisCache(get_redis(self._settings), ttl_seconds=_DEFAULT_CACHE_TTL)
        except Exception as exc:
            logger.debug("Adapter cache unavailable: %s", exc)
            return None

    async def _cached(self, kind: str, ticker: str, date: str, builder: Any) -> dict[str, Any]:
        symbol = normalize_ticker(ticker)
        cache = self._redis_cache()
        cache_key = f"{_ADAPTER_PREFIX}_{kind}"
        if cache is not None:
            try:
                hit = await cache.get(cache_key, symbol, date)
                if hit is not None:
                    return hit
            except Exception as exc:
                logger.debug("Adapter cache get failed: %s", exc)
        payload = await builder(symbol, date)
        payload = pandas_json_safe(payload)
        if cache is not None:
            try:
                await cache.set(cache_key, symbol, date, payload)
            except Exception as exc:
                logger.debug("Adapter cache set failed: %s", exc)
        return payload

    async def get_fundamentals_data(
        self, ticker: str, *, date: str | None = None
    ) -> dict[str, Any]:
        cache_date = _cache_date(date)

        async def _build(symbol: str, _date: str) -> dict[str, Any]:
            yahoo, sec = await asyncio.gather(
                _fetch_or_empty(self._yahoo, symbol),
                _fetch_or_empty(self._sec, symbol),
            )
            result = fundamentals_from_sources(symbol, yahoo, sec, as_of=_date)
            result["date"] = _date
            return result

        return await self._cached("fundamentals", ticker, cache_date, _build)

    async def get_technical_data(self, ticker: str, date: str) -> dict[str, Any]:
        async def _build(symbol: str, as_of: str) -> dict[str, Any]:
            if ingestion_stub_enabled():
                return stub_technical(symbol, as_of)
            try:
                ohlcv, indicators = await fetch_yfinance_technical(symbol, as_of)
            except NoMarketDataError as exc:
                # The vendor answered and has nothing. Distinct from "we never got
                # an answer": the analyst must decline to claim, not analyse [].
                logger.warning("No market data for %s: %s", symbol, exc)
                return empty_technical(
                    symbol,
                    as_of,
                    error=str(exc),
                    extra={
                        "no_market_data": True,
                        "requested_symbol": exc.symbol,
                        "queried_symbol": exc.canonical,
                        "detail": exc.detail,
                    },
                )
            except (VendorRateLimitError, VendorNotConfiguredError) as exc:
                # The vendor never answered. Never conflate with "no such history".
                retryable = isinstance(exc, VendorRateLimitError)
                logger.warning("Technical vendor unavailable for %s: %s", symbol, exc)
                return empty_technical(
                    symbol,
                    as_of,
                    error=str(exc),
                    extra={"vendor_unavailable": True, "retryable": retryable},
                )
            except Exception as exc:
                logger.warning("Technical fetch failed for %s: %s", symbol, exc)
                return empty_technical(symbol, as_of, error=str(exc))
            return {
                "ticker": symbol,
                "date": as_of,
                "source": "Yahoo Finance OHLCV + derived indicators",
                "ohlcv": ohlcv,
                "indicators": indicators,
                "stub": False,
            }

        return await self._cached("technical", ticker, _cache_date(date), _build)

    async def get_news_data(self, ticker: str, *, date: str | None = None) -> dict[str, Any]:
        cache_date = _cache_date(date)

        async def _build(symbol: str, _date: str) -> dict[str, Any]:
            news = await _fetch_or_empty(self._news, symbol)
            articles = articles_from_news(news, as_of=lookback_as_of(_date))
            return {
                "ticker": symbol,
                "date": _date,
                "source": "Quorum news ingestion",
                "articles": articles,
                "macro_indicators": {"article_count": len(articles)},
                "stub": news.stub,
            }

        return await self._cached("news", ticker, cache_date, _build)

    async def get_sentiment_data(self, ticker: str, *, date: str | None = None) -> dict[str, Any]:
        cache_date = _cache_date(date)

        async def _build(symbol: str, _date: str) -> dict[str, Any]:
            news, social = await asyncio.gather(
                _fetch_or_empty(self._news, symbol),
                _fetch_or_empty(self._social, symbol),
            )
            as_of = lookback_as_of(_date)
            articles = articles_from_news(news, as_of=as_of)
            social_posts = social_summary(social, as_of=as_of)
            tone = headline_tone_summary(articles)
            return {
                "ticker": symbol,
                "date": _date,
                "source": "Quorum news + social ingestion",
                "raw_article_count": len(articles),
                "articles_summary": tone,
                "sentiment_scores": {"placeholder": True, "details": tone},
                "social_posts": social_posts,
                "stub": news.stub or social.stub,
            }

        return await self._cached("sentiment", ticker, cache_date, _build)


_default_adapter: MarketDataAdapter | None = None


def get_market_data_adapter() -> MarketDataAdapter:
    global _default_adapter
    if _default_adapter is None:
        _default_adapter = MarketDataAdapter()
    return _default_adapter


async def get_fundamentals_data(ticker: str, *, date: str | None = None) -> dict[str, Any]:
    return await get_market_data_adapter().get_fundamentals_data(ticker, date=date)


async def get_technical_data(ticker: str, date: str) -> dict[str, Any]:
    return await get_market_data_adapter().get_technical_data(ticker, date)


async def get_news_data(ticker: str, *, date: str | None = None) -> dict[str, Any]:
    return await get_market_data_adapter().get_news_data(ticker, date=date)


async def get_sentiment_data(ticker: str, *, date: str | None = None) -> dict[str, Any]:
    return await get_market_data_adapter().get_sentiment_data(ticker, date=date)


def get_technical_data_sync(ticker: str, date: str) -> dict[str, Any]:
    """Sync wrapper for scripts/tests only — never call from inside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(get_technical_data(ticker, date))
    msg = (
        "get_technical_data_sync cannot run inside an active event loop; "
        "await get_technical_data instead"
    )
    raise RuntimeError(msg)


def format_technical_context(
    data: dict[str, Any],
    evidence_ids: list[str],
) -> str:
    """Format adapter technical payload for analyst prompts — ties numbers to evidence ids."""
    if not evidence_ids:
        return ""

    primary_id = evidence_ids[0]
    indicators = data.get("indicators") or {}
    ohlcv = data.get("ohlcv") or []
    latest = ohlcv[-1] if ohlcv else {}
    close = latest.get("Close") or latest.get("close")
    bar_date = latest.get("Date") or latest.get("date") or data.get("date")

    lines = [
        "## Technical market data (cite evidence_ids for every price/indicator claim)",
        f"Primary price evidence_id: {primary_id}",
        f"All Yahoo price evidence_ids: {', '.join(evidence_ids)}",
    ]
    if close is not None:
        lines.append(f"Latest close ({bar_date}): {close} — cite evidence_id {primary_id}")
    rsi = indicators.get("rsi_14")
    sma20 = indicators.get("sma_20")
    sma50 = indicators.get("sma_50")
    if rsi is not None:
        lines.append(f"RSI(14): {rsi:.2f} — derived from OHLCV; cite {primary_id}")
    if sma20 is not None:
        lines.append(f"SMA(20): {sma20:.2f} — cite {primary_id}")
    if sma50 is not None:
        lines.append(f"SMA(50): {sma50:.2f} — cite {primary_id}")

    if data.get("no_market_data") or data.get("vendor_unavailable"):
        lines.append(
            f"NO MARKET DATA: {data.get('technical_error') or 'the vendor returned no bars'}. "
            "Do not emit a price, indicator, or trend claim — state that technical "
            "evidence is unavailable for this run."
        )
        return "\n".join(lines)

    # The verified snapshot is deterministic ground truth and must be the LAST
    # substantive block: its "source of truth" directive refers to the table
    # immediately above it. An empty or too-short OHLCV payload raises, in which
    # case the context degrades to the header rather than failing the node.
    try:
        lines += [
            "",
            build_verified_market_snapshot(
                data.get("ticker") or "UNKNOWN",
                data.get("date"),
                ohlcv,
            ),
            "",
            format_indicator_guidance(),
        ]
    except ValueError as exc:
        logger.debug("No verified snapshot for %s: %s", data.get("ticker"), exc)

    if data.get("stub"):
        lines.append("Note: STUB market data — label uncertainty in claims.")
    return "\n".join(lines)


# Re-exported for back-compat: these moved to `ohlcv.py` but callers and tests
# still import them from here.
_stub_technical = stub_technical


__all__ = [
    "MarketDataAdapter",
    "df_to_ohlcv_records",
    "format_technical_context",
    "get_fundamentals_data",
    "get_market_data_adapter",
    "get_news_data",
    "get_sentiment_data",
    "get_technical_data",
    "get_technical_data_sync",
    "pandas_json_safe",
    "stub_technical",
]
