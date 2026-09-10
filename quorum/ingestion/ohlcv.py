"""OHLCV fetch plumbing — JSON coercion, as-of trimming, and the yfinance window.

Split out of ``adapter.py``, which had grown past the ~400-line convention. This
module owns everything between the vendor and a JSON-safe bar list: serialization
of pandas types, the point-in-time trim, the staleness guard, and the stub
generator. Indicator math lives in ``indicators.py``; orchestration, caching and
prompt formatting stay in ``adapter.py``.

Every path here is look-ahead safe: the requested window ends at the as-of date,
and the returned frame is re-trimmed afterwards because a verification path must
not trust the vendor to have honoured the window it was given.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from quorum.ingestion.base import NoMarketDataError, deterministic_seed
from quorum.ingestion.base import json_safe as _base_json_safe
from quorum.ingestion.date_window import is_stale_ohlcv, parse_as_of
from quorum.ingestion.indicators import price_indicators

logger = logging.getLogger(__name__)

# Calendar days of OHLCV history requested before the as-of date (~3-4 months,
# enough trading days for SMA(50) even across holiday-heavy stretches).
TECHNICAL_LOOKBACK_DAYS = 120


def pandas_json_safe(obj: Any) -> Any:
    """``base.json_safe`` extended with numpy/pandas types.

    Named apart from ``base.json_safe`` deliberately: that one is the plain
    JSONB coercion used across the ingestion layer, this one additionally knows
    how to flatten numpy scalars and pandas frames. Two same-named functions with
    different reach in one package is a trap, so the difference is in the name.
    Non-pandas values delegate to the base implementation, which stays the single
    definition of how a datetime/date/dict/list is serialized.
    """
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
            return {str(i): pandas_json_safe(v) for i, v in obj.items()}
        if isinstance(obj, pd.DataFrame):
            return df_to_ohlcv_records(obj) if not obj.empty else []
    except ImportError:
        pass
    if isinstance(obj, dict):
        return {str(k): pandas_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [pandas_json_safe(v) for v in obj]
    return _base_json_safe(obj)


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
                safe = pandas_json_safe(val)
                rec[str(col)] = None if safe == "nan" else safe
        records.append(rec)
    return records


def _bar_dates(hist: Any) -> Any:
    """Naive, midnight-normalized bar dates from an OHLCV frame (index or column)."""
    import pandas as pd

    if isinstance(hist.index, pd.DatetimeIndex):
        idx = hist.index.tz_localize(None) if hist.index.tz is not None else hist.index
        return pd.Series(idx.normalize(), index=hist.index)
    for candidate in ("Date", "Datetime", "date"):
        if candidate in hist.columns:
            parsed = pd.to_datetime(hist[candidate], errors="coerce", utc=True)
            return parsed.dt.tz_localize(None).dt.normalize()
    return None


def trim_history_to_as_of(hist: Any, as_of: date) -> Any:
    """Defensively drop any bar after the as-of date — never trust the vendor window."""
    import pandas as pd

    dates = _bar_dates(hist)
    if dates is None:
        return hist
    return hist[dates.to_numpy() <= pd.Timestamp(as_of).to_numpy()]


def latest_bar_date(hist: Any) -> date | None:
    import pandas as pd

    dates = _bar_dates(hist)
    if dates is None or len(dates) == 0:
        return None
    latest = dates.max()
    return None if pd.isna(latest) else pd.Timestamp(latest).date()


def stub_technical(ticker: str, as_of: str) -> dict[str, Any]:
    seed = deterministic_seed(ticker)
    base = round(50.0 + (seed % 450), 2)
    # Bars end at the as-of date so a stub run never fabricates future prices.
    end_date = parse_as_of(as_of) or datetime.now(UTC).date()
    ohlcv: list[dict[str, Any]] = []
    for offset in range(60):
        close = round(base * (1 + ((seed + offset) % 21 - 10) / 1000), 4)
        bar_date = (end_date - timedelta(days=59 - offset)).isoformat()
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

    return {
        "ticker": ticker,
        "date": as_of,
        "source": "Quorum stub OHLCV + derived indicators",
        "ohlcv": ohlcv,
        "indicators": pandas_json_safe(price_indicators(ohlcv, as_of=end_date)),
        "stub": True,
    }


async def fetch_yfinance_technical(
    ticker: str,
    as_of: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return await asyncio.to_thread(fetch_yfinance_technical_sync, ticker, as_of)


def fetch_yfinance_technical_sync(
    ticker: str,
    as_of: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """OHLCV rows and indicators as of ``as_of``.

    Raises ``NoMarketDataError`` when the vendor answers with nothing usable —
    empty, entirely post-cutoff, or stale — so the caller can tell "we asked and
    there is nothing" apart from "we never got an answer".
    """
    import yfinance as yf

    end_date = parse_as_of(as_of) or datetime.now(UTC).date()
    start_date = end_date - timedelta(days=TECHNICAL_LOOKBACK_DAYS)
    hist = yf.Ticker(ticker).history(
        # yfinance treats `end` as EXCLUSIVE, so ask for as_of + 1 day to make
        # the requested end date itself inclusive.
        start=start_date.isoformat(),
        end=(end_date + timedelta(days=1)).isoformat(),
        interval="1d",
        auto_adjust=True,
    )
    if hist is None or hist.empty:
        raise NoMarketDataError(ticker, detail=f"no rows between {start_date} and {end_date}")

    if hasattr(hist.columns, "nlevels") and hist.columns.nlevels > 1:
        hist.columns = hist.columns.get_level_values(0)

    hist = trim_history_to_as_of(hist, end_date)
    if hist.empty:
        raise NoMarketDataError(ticker, detail=f"every returned bar postdates {end_date}")

    latest = latest_bar_date(hist)
    if is_stale_ohlcv(latest, end_date):
        raise NoMarketDataError(
            ticker, detail=f"newest bar {latest} is far before the requested {end_date}"
        )

    ohlcv = df_to_ohlcv_records(hist)
    indicators: dict[str, Any] = {}
    if "Close" in hist.columns:
        indicators = price_indicators(hist, as_of=end_date)
        # Ticker.info is a present-day snapshot with no historical vintage —
        # only safe when the run is not dated in the past.
        if end_date >= datetime.now(UTC).date():
            try:
                info = yf.Ticker(ticker).info or {}
                indicators["yahoo_financial_gauge"] = {
                    "beta": info.get("beta"),
                    "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
                    "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
                }
            except Exception as exc:  # noqa: BLE001 — optional enrichment only
                logger.debug("Ticker.info unavailable for %s: %s", ticker, exc)

    return ohlcv, pandas_json_safe(indicators)


__all__ = [
    "TECHNICAL_LOOKBACK_DAYS",
    "df_to_ohlcv_records",
    "fetch_yfinance_technical",
    "fetch_yfinance_technical_sync",
    "pandas_json_safe",
    "latest_bar_date",
    "stub_technical",
    "trim_history_to_as_of",
]
