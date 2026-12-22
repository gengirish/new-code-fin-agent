"""Yahoo Finance quote ingestion via async HTTP."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceError,
    SourceItem,
    SourceResult,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    raise_for_throttle,
    utc_now,
)

logger = logging.getLogger(__name__)

_YAHOO_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
_YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
_YAHOO_SEARCH_URL = "https://query2.finance.yahoo.com/v1/finance/search"
_USER_AGENT = "Mozilla/5.0 (compatible; Quorum/0.1; research ingestion)"
_TIMEOUT_SECONDS = 15.0
# Daily bars older than this are treated as no data rather than as a live quote.
_MAX_BAR_AGE_DAYS = 10


def _raise_for_unknown_symbol(response: Any, requested: str, symbol: str) -> None:
    """Yahoo's chart API answers 404 "No data found" for a symbol it does not list.

    That is the vendor saying "nothing here" (bare ``TATASTEEL``), not a transport
    fault, so it must be ``NoMarketDataError`` -- otherwise the orchestrator retries
    it and records the market source as unreachable instead of the symbol as wrong.
    """
    if getattr(response, "status_code", None) == 404:
        raise NoMarketDataError(requested, symbol, "Yahoo has no listing for this symbol (404)")


class YahooFinanceSource(Source):
    """Fetch market quote and key statistics from Yahoo Finance."""

    source_type = "yahoo_finance"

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
            try:
                quote = await self._fetch_quote(client, symbol, requested=ticker)
            except (httpx.HTTPError, httpx.TimeoutException, SourceError) as exc:
                logger.info(
                    "Yahoo v7 quote unavailable for %s (%s), trying chart API",
                    symbol,
                    exc,
                )
                quote = await self._fetch_chart_quote(client, symbol, requested=ticker)
            items = self._normalize_quote(symbol, quote)
            try:
                bars = await self._fetch_chart_bars(client, symbol, requested=ticker)
                items.extend(self._normalize_ohlcv_bars(symbol, bars))
            except (httpx.HTTPError, httpx.TimeoutException, SourceError) as exc:
                logger.debug("Yahoo OHLCV bars unavailable for %s: %s", symbol, exc)
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
            )
        # Live mode never fabricates a quote: the typed error propagates so the
        # orchestrator records "no data" (no retry) or retries a transport fault.
        # Synthetic quotes exist only when QUORUM_INGESTION_STUB is set on purpose.
        except (httpx.HTTPError, httpx.TimeoutException, SourceError) as exc:
            logger.warning("Yahoo fetch failed for %s: %s", symbol, exc)
            raise
        finally:
            if self._owns_client and self._client is None:
                await client.aclose()

    async def _fetch_quote(
        self,
        client: httpx.AsyncClient,
        ticker: str,
        *,
        requested: str | None = None,
    ) -> dict[str, Any]:
        response = await client.get(_YAHOO_QUOTE_URL, params={"symbols": ticker})
        raise_for_throttle(response, vendor="Yahoo quote", symbol=ticker)
        response.raise_for_status()
        payload = response.json()
        results = payload.get("quoteResponse", {}).get("result") or []
        if not results:
            raise NoMarketDataError(requested or ticker, ticker, "empty quoteResponse.result")
        quote = results[0]
        has_price = quote.get("regularMarketPrice") is not None
        has_prev = quote.get("regularMarketPreviousClose") is not None
        if not has_price and not has_prev:
            raise NoMarketDataError(requested or ticker, ticker, "quote has no price fields")
        return quote

    async def _fetch_chart_quote(
        self,
        client: httpx.AsyncClient,
        ticker: str,
        *,
        requested: str | None = None,
    ) -> dict[str, Any]:
        response = await client.get(
            f"{_YAHOO_CHART_URL}/{ticker}",
            params={"interval": "1d", "range": "1d"},
        )
        raise_for_throttle(response, vendor="Yahoo chart", symbol=ticker)
        _raise_for_unknown_symbol(response, requested or ticker, ticker)
        response.raise_for_status()
        results = response.json().get("chart", {}).get("result") or []
        if not results:
            raise NoMarketDataError(requested or ticker, ticker, "empty chart.result")
        meta = results[0].get("meta") or {}
        price = meta.get("regularMarketPrice") or meta.get("chartPreviousClose")
        if price is None:
            raise NoMarketDataError(requested or ticker, ticker, "chart meta has no price")
        return {
            "regularMarketPrice": meta.get("regularMarketPrice"),
            "regularMarketPreviousClose": meta.get("chartPreviousClose")
            or meta.get("previousClose"),
            "regularMarketDayHigh": meta.get("regularMarketDayHigh"),
            "regularMarketDayLow": meta.get("regularMarketDayLow"),
            "regularMarketVolume": meta.get("regularMarketVolume"),
            "fiftyTwoWeekHigh": meta.get("fiftyTwoWeekHigh"),
            "fiftyTwoWeekLow": meta.get("fiftyTwoWeekLow"),
            "currency": meta.get("currency"),
            "fullExchangeName": meta.get("fullExchangeName"),
            "exchange": meta.get("exchangeName"),
            "shortName": meta.get("shortName") or meta.get("longName"),
        }

    def _normalize_quote(self, ticker: str, quote: dict[str, Any]) -> list[SourceItem]:
        price = quote.get("regularMarketPrice") or quote.get("regularMarketPreviousClose")
        pe = quote.get("trailingPE")
        market_cap = quote.get("marketCap")
        eps = quote.get("epsTrailingTwelveMonths")
        dividend_yield = quote.get("trailingAnnualDividendYield")
        beta = quote.get("beta")
        fifty_two_week_high = quote.get("fiftyTwoWeekHigh")
        fifty_two_week_low = quote.get("fiftyTwoWeekLow")
        volume = quote.get("regularMarketVolume")
        # Unknown currency stays unknown: defaulting to USD is how NSE quotes got
        # written up in dollars.
        currency = quote.get("currency") or None
        exchange = quote.get("fullExchangeName") or quote.get("exchange")
        unit = f" {currency}" if currency else " (currency not reported)"

        summary_parts = [f"{ticker} last price {price}{unit}"]
        if pe is not None:
            summary_parts.append(f"trailing P/E {pe:.2f}" if isinstance(pe, float) else f"P/E {pe}")
        if market_cap is not None:
            summary_parts.append(f"market cap {market_cap:,}{unit}")
        content = "; ".join(summary_parts) + "."

        metadata: dict[str, Any] = {
            "ticker": ticker,
            "price": price,
            "previous_close": quote.get("regularMarketPreviousClose"),
            "open": quote.get("regularMarketOpen"),
            "day_high": quote.get("regularMarketDayHigh"),
            "day_low": quote.get("regularMarketDayLow"),
            "volume": volume,
            "pe_ratio": pe,
            "eps": eps,
            "market_cap": market_cap,
            "dividend_yield": dividend_yield,
            "beta": beta,
            "fifty_two_week_high": fifty_two_week_high,
            "fifty_two_week_low": fifty_two_week_low,
            "currency": currency,
            "exchange": exchange,
            "short_name": quote.get("shortName"),
            "sector": quote.get("sector"),
            "industry": quote.get("industry"),
        }

        return [
            SourceItem(
                source_ref=f"yahoo:quote:{ticker}",
                span=f"Yahoo Finance quote · {exchange or 'market'} · {currency or 'currency n/a'}",
                content=content,
                metadata=metadata,
            )
        ]

    async def _fetch_chart_bars(
        self,
        client: httpx.AsyncClient,
        ticker: str,
        *,
        range_: str = "3mo",
        requested: str | None = None,
    ) -> list[dict[str, Any]]:
        response = await client.get(
            f"{_YAHOO_CHART_URL}/{ticker}",
            params={"interval": "1d", "range": range_},
        )
        raise_for_throttle(response, vendor="Yahoo chart", symbol=ticker)
        _raise_for_unknown_symbol(response, requested or ticker, ticker)
        response.raise_for_status()
        results = response.json().get("chart", {}).get("result") or []
        if not results:
            raise NoMarketDataError(requested or ticker, ticker, "empty chart history")

        result = results[0]
        timestamps = result.get("timestamp") or []
        quote = (result.get("indicators") or {}).get("quote") or [{}]
        quote_row = quote[0] if quote else {}
        opens = quote_row.get("open") or []
        highs = quote_row.get("high") or []
        lows = quote_row.get("low") or []
        closes = quote_row.get("close") or []
        volumes = quote_row.get("volume") or []

        bars: list[dict[str, Any]] = []
        for index, ts in enumerate(timestamps):
            close = closes[index] if index < len(closes) else None
            if close is None:
                continue
            bar_dt = datetime.fromtimestamp(int(ts), tz=UTC).date()
            bars.append(
                {
                    "date": bar_dt,
                    "open": opens[index] if index < len(opens) else None,
                    "high": highs[index] if index < len(highs) else None,
                    "low": lows[index] if index < len(lows) else None,
                    "close": close,
                    "volume": volumes[index] if index < len(volumes) else None,
                }
            )
        if not bars:
            raise NoMarketDataError(requested or ticker, ticker, "no closes in chart history")
        newest = bars[-1]["date"]
        age_days = (utc_now().date() - newest).days
        if age_days > _MAX_BAR_AGE_DAYS:
            # Stale data is a different cause but the same caller reaction as
            # empty data, so it shares NoMarketDataError and differs in detail.
            raise NoMarketDataError(
                requested or ticker,
                ticker,
                f"newest bar {newest.isoformat()} is {age_days} days old",
            )
        return bars

    def _normalize_ohlcv_bars(self, ticker: str, bars: list[dict[str, Any]]) -> list[SourceItem]:
        items: list[SourceItem] = []
        for bar in bars[-5:]:
            bar_date = bar.get("date")
            if bar_date is None:
                continue
            date_str = bar_date.isoformat() if hasattr(bar_date, "isoformat") else str(bar_date)
            close = bar.get("close")
            content = (
                f"{ticker} daily OHLCV {date_str}: "
                f"O={bar.get('open')} H={bar.get('high')} L={bar.get('low')} "
                f"C={close} V={bar.get('volume')}."
            )
            items.append(
                SourceItem(
                    source_ref=f"yahoo:ohlcv:{ticker}:{date_str}",
                    span=f"Yahoo Finance daily · {date_str}",
                    content=content,
                    metadata={
                        "ticker": ticker,
                        "date": date_str,
                        "open": bar.get("open"),
                        "high": bar.get("high"),
                        "low": bar.get("low"),
                        "close": close,
                        "price": close,
                        "volume": bar.get("volume"),
                        "content_kind": "ohlcv_bar",
                    },
                )
            )
        return items

    def _stub_result(self, ticker: str, *, reason: str = "QUORUM_INGESTION_STUB") -> SourceResult:
        seed = deterministic_seed(ticker)
        price = round(50.0 + (seed % 450), 2)
        pe = round(12.0 + (seed % 28), 2)
        market_cap = (seed % 900 + 100) * 1_000_000_000
        eps = round(price / pe, 2)
        content = (
            f"[STUB] {ticker} synthetic quote: price {price} USD; "
            f"trailing P/E {pe}; market cap {market_cap:,}. "
            "Not live market data."
        )
        stub_date = utc_now().date() - timedelta(days=1)
        ohlcv_item = SourceItem(
            source_ref=f"yahoo:ohlcv:{ticker}:{stub_date.isoformat()}",
            span=f"Yahoo Finance daily · {stub_date.isoformat()} · STUB",
            content=(
                f"[STUB] {ticker} daily OHLCV {stub_date.isoformat()}: "
                f"O={round(price * 0.99, 2)} H={round(price * 1.01, 2)} "
                f"L={round(price * 0.98, 2)} C={price}."
            ),
            metadata={
                "ticker": ticker,
                "date": stub_date.isoformat(),
                "open": round(price * 0.99, 2),
                "high": round(price * 1.01, 2),
                "low": round(price * 0.98, 2),
                "close": price,
                "price": price,
                "volume": (seed % 50 + 1) * 1_000_000,
                "content_kind": "ohlcv_bar",
                "stub": True,
                "stub_reason": reason,
            },
        )
        quote_item = SourceItem(
            source_ref=f"yahoo:quote:{ticker}",
            span="Yahoo Finance quote · STUB",
            content=content,
            metadata={
                "ticker": ticker,
                "price": price,
                "pe_ratio": pe,
                "eps": eps,
                "market_cap": market_cap,
                "dividend_yield": round((seed % 40) / 1000, 4),
                "beta": round(0.8 + (seed % 120) / 100, 2),
                "fifty_two_week_high": round(price * 1.25, 2),
                "fifty_two_week_low": round(price * 0.75, 2),
                "volume": (seed % 50 + 1) * 1_000_000,
                "stub": True,
                "stub_reason": reason,
            },
        )
        return SourceResult(
            items=[quote_item, ohlcv_item],
            fetched_at=utc_now(),
            source_type=self.source_type,
            stub=True,
        )


async def suggest_listings(
    symbol: str,
    *,
    client: httpx.AsyncClient | None = None,
    limit: int = 4,
) -> list[dict[str, str]]:
    """Equity listings Yahoo's search knows for ``symbol``, for a "did you mean" hint.

    ``TATASTEEL`` has no bare Yahoo quote; search returns ``TATASTEEL.NS`` (NSE)
    and ``TATASTEEL.BO`` (BSE). One request, best effort: any failure returns
    ``[]`` so the caller falls back to a generic message. Never guesses a suffix
    itself -- ``INFY`` is both an NSE stock and a US ADR.
    """
    owns = client is None
    http = client or httpx.AsyncClient(
        timeout=_TIMEOUT_SECONDS, headers={"User-Agent": _USER_AGENT}
    )
    try:
        response = await http.get(
            _YAHOO_SEARCH_URL,
            params={"q": symbol, "quotesCount": 8, "newsCount": 0},
        )
        response.raise_for_status()
        quotes = response.json().get("quotes") or []
    except (httpx.HTTPError, httpx.TimeoutException, ValueError) as exc:
        logger.info("Yahoo listing search failed for %s: %s", symbol, exc)
        return []
    finally:
        if owns:
            await http.aclose()

    wanted = symbol.upper()
    suggestions: list[dict[str, str]] = []
    for quote in quotes:
        candidate = str(quote.get("symbol") or "").upper()
        if quote.get("quoteType") != "EQUITY" or candidate == wanted:
            continue
        # Only listings of the same symbol on another exchange, not fuzzy matches.
        if candidate.split(".")[0] != wanted.split(".")[0]:
            continue
        suggestions.append(
            {
                "symbol": candidate,
                "exchange": str(quote.get("exchDisp") or quote.get("exchange") or ""),
                "name": str(quote.get("shortname") or quote.get("longname") or ""),
            }
        )
        if len(suggestions) >= limit:
            break
    return suggestions
