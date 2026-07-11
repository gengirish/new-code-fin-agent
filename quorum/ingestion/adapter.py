"""Unified market data adapter for analyst agents — JSON-safe OHLCV, fundamentals, news."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from quorum.config import Settings, get_settings
from quorum.ingestion.base import (
    SourceItem,
    SourceResult,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    utc_now,
)
from quorum.ingestion.cache import RedisCache
from quorum.ingestion.news import NewsSource
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource
from quorum.infra.redis_client import get_redis

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_TTL = 3600
_ADAPTER_PREFIX = "adapter"
_CACHE_UNSET = object()


def _json_safe(obj: Any) -> Any:
    """Recursively convert common non-JSON types for serialization."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, datetime):
        return obj.isoformat()
    try:
        import numpy as np

        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, (np.integer, np.floating, np.bool_)):
            return obj.item()
    except ImportError:
        pass
    try:
        import pandas as pd

        if isinstance(obj, pd.Timestamp):
            return obj.isoformat()
        if isinstance(obj, pd.Series):
            return {str(i): _json_safe(v) for i, v in obj.items()}
        if isinstance(obj, pd.DataFrame):
            return df_to_ohlcv_records(obj) if not obj.empty else []
    except ImportError:
        pass
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return str(obj)


def df_to_ohlcv_records(df: Any) -> list[dict[str, Any]]:
    """Convert a pandas OHLCV frame to JSON-safe row dicts."""
    try:
        import pandas as pd
    except ImportError:
        return []

    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return []

    out = df.copy()
    if isinstance(out.index, pd.DatetimeIndex):
        out = out.reset_index()
        if out.columns[0] != "Date" and "index" in out.columns:
            out = out.rename(columns={"index": "Date"})

    records: list[dict[str, Any]] = []
    for _, row in out.iterrows():
        rec: dict[str, Any] = {}
        for col in out.columns:
            val = row[col]
            if isinstance(val, (pd.Timestamp, datetime)):
                rec[str(col)] = val.isoformat()
            elif isinstance(val, float) and pd.isna(val):
                rec[str(col)] = None
            else:
                safe = _json_safe(val)
                rec[str(col)] = None if safe == "nan" else safe
        records.append(rec)
    return records


def simple_price_indicators(closes: Any) -> dict[str, Any]:
    """RSI(14) and SMA(20/50) from a close price series."""
    try:
        import numpy as np
        import pandas as pd
    except ImportError:
        return {}

    s = closes.dropna() if hasattr(closes, "dropna") else pd.Series(closes).dropna()
    if len(s) < 15:
        return {}

    delta = s.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    out: dict[str, Any] = {}
    out["rsi_14"] = float(rsi.iloc[-1]) if pd.notna(rsi.iloc[-1]) else None
    out["sma_20"] = float(s.rolling(20).mean().iloc[-1]) if len(s) >= 20 else None
    out["sma_50"] = float(s.rolling(50).mean().iloc[-1]) if len(s) >= 50 else None
    return out


def _cache_date(value: str | None = None) -> str:
    if value:
        return value[:10]
    return RedisCache.cache_date()


def _articles_from_news(result: SourceResult) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    for item in result.items:
        meta = item.metadata or {}
        articles.append(
            {
                "title": meta.get("title") or item.span,
                "description": item.content,
                "url": meta.get("url"),
                "published_at": meta.get("published_at"),
                "source": meta.get("source") or meta.get("source_name"),
                "source_ref": item.source_ref,
            }
        )
    return _json_safe(articles)


def _headline_tone_summary(articles: list[dict[str, Any]]) -> dict[str, Any]:
    titles = [str(a.get("title") or "") for a in articles[:20] if a.get("title")]
    return {
        "aggregate_score": None,
        "aggregate_label": "neutral",
        "note": "Headline tone is a placeholder summary; no LLM sentiment model configured.",
        "article_count": len(articles),
        "headline_sample": titles[:5],
    }


def _social_summary(result: SourceResult) -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    for item in result.items:
        meta = item.metadata or {}
        posts.append(
            {
                "platform": meta.get("platform"),
                "content": item.content[:400],
                "url": meta.get("url"),
                "posted_at": meta.get("posted_at") or meta.get("created_at"),
                "sentiment": meta.get("sentiment"),
                "source_ref": item.source_ref,
            }
        )
    return _json_safe(posts)


def _fundamentals_from_sources(
    ticker: str,
    yahoo: SourceResult,
    sec: SourceResult,
) -> dict[str, Any]:
    quote_meta: dict[str, Any] = {}
    if yahoo.items:
        quote_meta = dict(yahoo.items[0].metadata or {})

    filings_10k: list[dict[str, Any]] = []
    filings_10q: list[dict[str, Any]] = []
    for item in sec.items:
        meta = item.metadata or {}
        form = meta.get("form_type")
        row = {
            "form_type": form,
            "filing_date": meta.get("filing_date") or meta.get("filed_at"),
            "accession_number": meta.get("accession_number") or meta.get("accession_no"),
            "source_ref": item.source_ref,
            "span": item.span,
        }
        if form == "10-K":
            filings_10k.append(row)
        elif form == "10-Q":
            filings_10q.append(row)

    return {
        "ticker": ticker,
        "source": "Quorum Yahoo + SEC ingestion sources",
        "valuation": _json_safe(
            {
                "price": quote_meta.get("price"),
                "pe_ratio": quote_meta.get("pe_ratio"),
                "eps": quote_meta.get("eps"),
                "market_cap": quote_meta.get("market_cap"),
                "dividend_yield": quote_meta.get("dividend_yield"),
                "beta": quote_meta.get("beta"),
                "fifty_two_week_high": quote_meta.get("fifty_two_week_high"),
                "fifty_two_week_low": quote_meta.get("fifty_two_week_low"),
            }
        ),
        "company_profile": _json_safe(
            {
                "name": quote_meta.get("short_name"),
                "sector": quote_meta.get("sector"),
                "industry": quote_meta.get("industry"),
                "exchange": quote_meta.get("exchange"),
                "currency": quote_meta.get("currency"),
            }
        ),
        "real_time": _json_safe(
            {
                "price": quote_meta.get("price"),
                "previous_close": quote_meta.get("previous_close"),
                "open": quote_meta.get("open"),
                "day_high": quote_meta.get("day_high"),
                "day_low": quote_meta.get("day_low"),
                "volume": quote_meta.get("volume"),
            }
        ),
        "financials": {"yahoo_indicators": quote_meta},
        "sec_filings": {
            "filings_10k": filings_10k[:5],
            "filings_10q": filings_10q[:5],
        },
        "sec_company_facts_summary": {"available": bool(sec.items), "filing_count": len(sec.items)},
        "stub": yahoo.stub or sec.stub,
    }


def _stub_technical(ticker: str, date: str) -> dict[str, Any]:
    seed = deterministic_seed(ticker)
    base = round(50.0 + (seed % 450), 2)
    ohlcv: list[dict[str, Any]] = []
    for offset in range(60):
        close = round(base * (1 + ((seed + offset) % 21 - 10) / 1000), 4)
        bar_date = f"2024-01-{offset + 1:02d}" if offset < 31 else f"2024-02-{offset - 30:02d}"
        ohlcv.append(
            {
                "Date": bar_date,
                "Open": round(close * 0.99, 4),
                "High": round(close * 1.01, 4),
                "Low": round(close * 0.98, 4),
                "Close": close,
                "Volume": (seed + offset) % 5_000_000 + 100_000,
            }
        )
    try:
        import pandas as pd

        indicators = simple_price_indicators(pd.Series([r["Close"] for r in ohlcv]))
    except ImportError:
        indicators = {"rsi_14": 50.0, "sma_20": base, "sma_50": base * 0.98}

    return {
        "ticker": ticker,
        "date": date,
        "source": "Quorum stub OHLCV + derived indicators",
        "ohlcv": ohlcv,
        "indicators": _json_safe(indicators),
        "stub": True,
    }


async def _fetch_yfinance_technical(ticker: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return await asyncio.to_thread(_fetch_yfinance_technical_sync, ticker)


def _fetch_yfinance_technical_sync(ticker: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    import yfinance as yf

    hist = yf.Ticker(ticker).history(period="3mo", interval="1d", auto_adjust=True)
    if hist is None or hist.empty:
        return [], {}

    if hasattr(hist.columns, "nlevels") and hist.columns.nlevels > 1:
        hist.columns = hist.columns.get_level_values(0)

    ohlcv = df_to_ohlcv_records(hist)
    indicators: dict[str, Any] = {}
    if "Close" in hist.columns:
        indicators = simple_price_indicators(hist["Close"].astype(float))
        try:
            info = yf.Ticker(ticker).info or {}
            indicators["yahoo_financial_gauge"] = {
                "beta": info.get("beta"),
                "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
                "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
            }
        except Exception:
            pass

    return ohlcv, _json_safe(indicators)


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
        payload = _json_safe(payload)
        if cache is not None:
            try:
                await cache.set(cache_key, symbol, date, payload)
            except Exception as exc:
                logger.debug("Adapter cache set failed: %s", exc)
        return payload

    async def get_fundamentals_data(self, ticker: str, *, date: str | None = None) -> dict[str, Any]:
        cache_date = _cache_date(date)

        async def _build(symbol: str, _date: str) -> dict[str, Any]:
            yahoo, sec = await asyncio.gather(
                self._yahoo.fetch(symbol),
                self._sec.fetch(symbol),
            )
            result = _fundamentals_from_sources(symbol, yahoo, sec)
            result["date"] = _date
            return result

        return await self._cached("fundamentals", ticker, cache_date, _build)

    async def get_technical_data(self, ticker: str, date: str) -> dict[str, Any]:
        async def _build(symbol: str, as_of: str) -> dict[str, Any]:
            if ingestion_stub_enabled():
                return _stub_technical(symbol, as_of)
            try:
                ohlcv, indicators = await _fetch_yfinance_technical(symbol)
            except Exception as exc:
                logger.warning("Technical fetch failed for %s: %s", symbol, exc)
                return {
                    "ticker": symbol,
                    "date": as_of,
                    "source": "Yahoo Finance OHLCV + derived indicators",
                    "ohlcv": [],
                    "indicators": {},
                    "technical_error": str(exc),
                    "stub": False,
                }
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
            news = await self._news.fetch(symbol)
            articles = _articles_from_news(news)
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
                self._news.fetch(symbol),
                self._social.fetch(symbol),
            )
            articles = _articles_from_news(news)
            social_posts = _social_summary(social)
            tone = _headline_tone_summary(articles)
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
    if data.get("stub"):
        lines.append("Note: STUB market data — label uncertainty in claims.")
    return "\n".join(lines)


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
    "simple_price_indicators",
]
