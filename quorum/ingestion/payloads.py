"""Analyst-facing payload shaping — turns raw ``SourceResult`` rows into prompt data.

Split out of ``adapter.py`` to keep it under the ~400-line convention. Everything
here is a pure function of already-fetched source rows plus the run's as-of date;
fetching, caching and prompt formatting stay in ``adapter.py``.

The as-of trimming lives at this layer on purpose: the news and social sources
fetch "recent" content with only a lower bound, and this is the first place that
knows what date the run is actually dated to.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from quorum.ingestion.base import SourceResult
from quorum.ingestion.date_window import is_known_by, parse_as_of, withhold_live_profile
from quorum.ingestion.ohlcv import pandas_json_safe

__all__ = [
    "articles_from_news",
    "empty_technical",
    "fundamentals_from_sources",
    "headline_tone_summary",
    "lookback_as_of",
    "social_summary",
]


def lookback_as_of(value: str | None) -> date | None:
    """The run's as-of date when it is in the past, else None (a live run)."""
    parsed = parse_as_of(value)
    if parsed is None or parsed >= date.today():
        return None
    return parsed


def articles_from_news(
    result: SourceResult,
    *,
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """News shaped for the analyst, trimmed to what was published by ``as_of``.

    The news sources fetch "recent" articles with only a lower bound, so the
    upper bound has to be applied here — this is the layer that knows the run's
    as-of date. Without it a past-dated run reads today's headlines.
    """
    articles: list[dict[str, Any]] = []
    for item in result.items:
        meta = item.metadata or {}
        if not is_known_by(meta.get("published_at"), as_of):
            continue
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
    return pandas_json_safe(articles)


def headline_tone_summary(articles: list[dict[str, Any]]) -> dict[str, Any]:
    titles = [str(a.get("title") or "") for a in articles[:20] if a.get("title")]
    return {
        "aggregate_score": None,
        "aggregate_label": "neutral",
        "note": "Headline tone is a placeholder summary; no LLM sentiment model configured.",
        "article_count": len(articles),
        "headline_sample": titles[:5],
    }


def social_summary(
    result: SourceResult,
    *,
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """Social posts trimmed to what was posted by ``as_of`` (see articles_from_news)."""
    posts: list[dict[str, Any]] = []
    for item in result.items:
        meta = item.metadata or {}
        if not is_known_by(meta.get("posted_at") or meta.get("created_at"), as_of):
            continue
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
    return pandas_json_safe(posts)


def filing_is_known_by(meta: dict[str, Any], as_of: date | None) -> bool:
    """SEC filings are point-in-time: keep those filed on or before the run date."""
    if as_of is None:
        return True
    filed = parse_as_of(meta.get("filing_date") or meta.get("filed_at"))
    return filed is None or filed <= as_of


def fundamentals_from_sources(
    ticker: str,
    yahoo: SourceResult,
    sec: SourceResult,
    *,
    as_of: str | None = None,
) -> dict[str, Any]:
    # A past-dated run must not see the live company profile: vendor overview
    # data has no historical vintage, so it is post-decision information.
    withheld_notice = withhold_live_profile(as_of, ticker)
    as_of_date = parse_as_of(as_of)

    quote_meta: dict[str, Any] = {}
    if yahoo.items and withheld_notice is None:
        quote_meta = dict(yahoo.items[0].metadata or {})

    filings_10k: list[dict[str, Any]] = []
    filings_10q: list[dict[str, Any]] = []
    for item in sec.items:
        meta = item.metadata or {}
        if not filing_is_known_by(meta, as_of_date):
            continue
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

    visible_filings = [*filings_10k, *filings_10q]
    payload: dict[str, Any] = {
        "ticker": ticker,
        "source": "Quorum Yahoo + SEC ingestion sources",
        "valuation": pandas_json_safe(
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
        "company_profile": pandas_json_safe(
            {
                "name": quote_meta.get("short_name"),
                "sector": quote_meta.get("sector"),
                "industry": quote_meta.get("industry"),
                "exchange": quote_meta.get("exchange"),
                "currency": quote_meta.get("currency"),
            }
        ),
        "real_time": pandas_json_safe(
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
        "sec_company_facts_summary": {
            "available": bool(visible_filings),
            "filing_count": len(visible_filings),
        },
        "stub": yahoo.stub or sec.stub,
        "live_profile_withheld": withheld_notice is not None,
    }
    if withheld_notice is not None:
        payload["notice"] = withheld_notice
        payload["source"] = "Quorum SEC ingestion (point-in-time); live profile withheld"
    return payload


def empty_technical(
    symbol: str,
    as_of: str,
    *,
    error: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A technical payload carrying no bars, tagged with why."""
    payload = {
        "ticker": symbol,
        "date": as_of,
        "source": "Yahoo Finance OHLCV + derived indicators",
        "ohlcv": [],
        "indicators": {},
        "technical_error": error,
        "stub": False,
    }
    payload.update(extra or {})
    return payload
