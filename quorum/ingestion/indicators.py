"""Technical indicator suite and deterministic verified-data snapshot.

Two jobs, both no-LLM and deterministic:

1. ``compute_indicators`` — a full ``stockstats`` indicator suite over an OHLCV
   frame, replacing the hand-rolled RSI/SMA stub. One indicator failing to
   compute degrades to ``None``/``N/A`` instead of sinking the whole set.
2. ``build_verified_market_snapshot`` — a ground-truth markdown snapshot (latest
   OHLCV row on or before the analysis date, indicator values at that row,
   recent closes) that the technical analyst is told to treat as the source of
   truth for any exact numeric claim. The analyst is an LLM and can confabulate
   a Bollinger band or a "historically validated bounce"; in Quorum every claim
   ships with an evidence ref, so a fabricated number arrives looking
   provenanced. This snapshot is the guardrail.

Ported (semantics only) from the Apache-2.0 TradingAgents dataflows.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import pandas as pd

# Per-indicator usage guidance, carried into the analyst prompt so the model
# knows what each number means, how to use it, and where it misleads.
INDICATOR_GUIDANCE: dict[str, str] = {
    # Moving averages
    "close_50_sma": (
        "50 SMA: A medium-term trend indicator. "
        "Usage: Identify trend direction and serve as dynamic support/resistance. "
        "Tips: It lags price; combine with faster indicators for timely signals."
    ),
    "close_200_sma": (
        "200 SMA: A long-term trend benchmark. "
        "Usage: Confirm overall market trend and identify golden/death cross setups. "
        "Tips: It reacts slowly; best for strategic trend confirmation rather than "
        "frequent trading entries."
    ),
    "close_10_ema": (
        "10 EMA: A responsive short-term average. "
        "Usage: Capture quick shifts in momentum and potential entry points. "
        "Tips: Prone to noise in choppy markets; use alongside longer averages for "
        "filtering false signals."
    ),
    # MACD family
    "macd": (
        "MACD: Computes momentum via differences of EMAs. "
        "Usage: Look for crossovers and divergence as signals of trend changes. "
        "Tips: Confirm with other indicators in low-volatility or sideways markets."
    ),
    "macds": (
        "MACD Signal: An EMA smoothing of the MACD line. "
        "Usage: Use crossovers with the MACD line to trigger trades. "
        "Tips: Should be part of a broader strategy to avoid false positives."
    ),
    "macdh": (
        "MACD Histogram: Shows the gap between the MACD line and its signal. "
        "Usage: Visualize momentum strength and spot divergence early. "
        "Tips: Can be volatile; complement with additional filters in fast-moving markets."
    ),
    # Momentum
    "rsi": (
        "RSI: Measures momentum to flag overbought/oversold conditions. "
        "Usage: Apply 70/30 thresholds and watch for divergence to signal reversals. "
        "Tips: In strong trends, RSI may remain extreme; always cross-check with trend analysis."
    ),
    # Volatility
    "boll": (
        "Bollinger Middle: A 20 SMA serving as the basis for Bollinger Bands. "
        "Usage: Acts as a dynamic benchmark for price movement. "
        "Tips: Combine with the upper and lower bands to effectively spot breakouts or reversals."
    ),
    "boll_ub": (
        "Bollinger Upper Band: Typically 2 standard deviations above the middle line. "
        "Usage: Signals potential overbought conditions and breakout zones. "
        "Tips: Confirm signals with other tools; prices may ride the band in strong trends."
    ),
    "boll_lb": (
        "Bollinger Lower Band: Typically 2 standard deviations below the middle line. "
        "Usage: Indicates potential oversold conditions. "
        "Tips: Use additional analysis to avoid false reversal signals."
    ),
    "atr": (
        "ATR: Averages true range to measure volatility. "
        "Usage: Set stop-loss levels and adjust position sizes based on current market volatility. "
        "Tips: It's a reactive measure, so use it as part of a broader risk management strategy."
    ),
    # Volume-based
    "vwma": (
        "VWMA: A moving average weighted by volume. "
        "Usage: Confirm trends by integrating price action with volume data. "
        "Tips: Watch for skewed results from volume spikes; use in combination with other "
        "volume analyses."
    ),
    "mfi": (
        "MFI: The Money Flow Index is a momentum indicator that uses both price and volume to "
        "measure buying and selling pressure. "
        "Usage: Identify overbought (>80) or oversold (<20) conditions and confirm the strength "
        "of trends or reversals. "
        "Tips: Use alongside RSI or MACD to confirm signals; divergence between price and MFI "
        "can indicate potential reversals."
    ),
}

# Fixed suite so every run produces the same shape.
DEFAULT_INDICATORS: tuple[str, ...] = (
    "close_10_ema",
    "close_50_sma",
    "close_200_sma",
    "rsi",
    "boll",
    "boll_ub",
    "boll_lb",
    "macd",
    "macds",
    "macdh",
    "atr",
    "vwma",
)

# Back-compat aliases: the keys `simple_price_indicators` used to emit.
_LEGACY_ALIASES: dict[str, str] = {
    "rsi_14": "rsi",
    "sma_20": "boll",  # Bollinger middle band is a 20-period SMA of close
    "sma_50": "close_50_sma",
}

_PRICE_COLUMNS = ("Open", "High", "Low", "Close", "Volume")
_MAX_LOOK_BACK_ROWS = 30


def _rename_date_column(data: pd.DataFrame) -> pd.DataFrame:
    """Normalize whatever the date column is called to ``Date``."""
    if "Date" in data.columns:
        return data
    for candidate in ("Datetime", "date", "datetime", "index"):
        if candidate in data.columns:
            return data.rename(columns={candidate: "Date"})
    return data


def normalize_ohlcv_frame(data: Any) -> pd.DataFrame:
    """Coerce OHLCV input into a ``Date``-sorted frame with capitalized price columns.

    Accepts a DataFrame (``Date`` column or DatetimeIndex, any capitalization) or
    the JSON-safe row dicts the market adapter produces. Returns an empty frame
    when nothing usable is present rather than raising.
    """
    if data is None:
        return pd.DataFrame()
    if isinstance(data, pd.DataFrame):
        df = data.copy()
    elif isinstance(data, Sequence) and not isinstance(data, (str, bytes)):
        rows = [dict(r) for r in data if isinstance(r, Mapping)]
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
    else:
        return pd.DataFrame()

    if df.empty:
        return pd.DataFrame()

    if isinstance(df.index, pd.DatetimeIndex) and "Date" not in df.columns:
        df = df.reset_index()
    df = _rename_date_column(df)

    # Case-normalize price columns (adapters and stockstats both emit lowercase).
    lowered = {str(c).lower(): c for c in df.columns}
    for wanted in _PRICE_COLUMNS:
        src = lowered.get(wanted.lower())
        if src is not None and src != wanted:
            df = df.rename(columns={src: wanted})

    if "Date" not in df.columns or "Close" not in df.columns:
        return pd.DataFrame()

    df["Date"] = pd.to_datetime(df["Date"], errors="coerce", utc=True)
    df = df.dropna(subset=["Date"])
    if df.empty:
        return pd.DataFrame()
    df["Date"] = df["Date"].dt.tz_localize(None).dt.normalize()

    present = [c for c in _PRICE_COLUMNS if c in df.columns]
    df[present] = df[present].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["Close"])
    return df.sort_values("Date").reset_index(drop=True)


def _as_of_cutoff(df: pd.DataFrame, curr_date: Any) -> pd.DataFrame:
    """Drop rows after ``curr_date``. Never trusts its input to be pre-filtered."""
    if df.empty or curr_date is None:
        return df
    cutoff = pd.to_datetime(curr_date, errors="coerce")
    if pd.isna(cutoff):
        return df
    if getattr(cutoff, "tzinfo", None) is not None:
        cutoff = cutoff.tz_localize(None)
    return df[df["Date"] <= cutoff.normalize()]


def _wrap(df: pd.DataFrame) -> Any:
    """Wrap a frame for stockstats.

    ``stockstats.wrap()`` lowercases columns and adds indicator columns as they
    are requested, so raw prices must still be read from the original frame.
    """
    from stockstats import wrap

    return wrap(df.copy())


def _to_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def compute_indicators(
    data: Any,
    indicators: Iterable[str] | None = None,
    *,
    as_of: Any = None,
) -> dict[str, float | None]:
    """Latest value of each requested indicator, computed with ``stockstats``.

    One indicator that cannot be computed (missing volume, too short a series,
    an unknown name) becomes ``None`` — it never sinks the rest of the set.
    Returns every requested key, always.
    """
    selected = tuple(indicators or DEFAULT_INDICATORS)
    out: dict[str, float | None] = dict.fromkeys(selected)

    df = _as_of_cutoff(normalize_ohlcv_frame(data), as_of)
    if df.empty:
        return out

    try:
        stock_df = _wrap(df)
    except Exception:  # noqa: BLE001 — a bad frame degrades the whole set, not the caller
        return out

    for name in selected:
        try:
            series = stock_df[name]  # triggers the stockstats calculation
            out[name] = _to_float(series.iloc[-1])
        except Exception:  # noqa: BLE001 — one bad indicator must not sink the suite
            out[name] = None
    return out


def price_indicators(
    data: Any,
    indicators: Iterable[str] | None = None,
    *,
    as_of: Any = None,
) -> dict[str, Any]:
    """The full suite plus the legacy ``rsi_14`` / ``sma_20`` / ``sma_50`` keys.

    Drop-in replacement for ``simple_price_indicators``: existing consumers that
    read the legacy keys keep working while new consumers get the whole suite.
    """
    values = compute_indicators(data, indicators, as_of=as_of)
    out: dict[str, Any] = dict(values)
    for legacy, source in _LEGACY_ALIASES.items():
        if source in values:
            out[legacy] = values[source]
    return out


def indicator_guidance(indicators: Iterable[str] | None = None) -> dict[str, str]:
    """Usage guidance for each requested indicator (unknown names are skipped)."""
    selected = tuple(indicators or DEFAULT_INDICATORS)
    return {name: INDICATOR_GUIDANCE[name] for name in selected if name in INDICATOR_GUIDANCE}


def format_indicator_guidance(indicators: Iterable[str] | None = None) -> str:
    """Guidance rendered as a markdown bullet list for the analyst prompt."""
    guidance = indicator_guidance(indicators)
    if not guidance:
        return ""
    lines = ["### Indicator usage guidance", ""]
    lines += [f"- **{name}** — {text}" for name, text in guidance.items()]
    return "\n".join(lines)


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    try:
        if pd.isna(value):
            return "N/A"
    except (TypeError, ValueError):
        return str(value)
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


SNAPSHOT_INSTRUCTION = (
    "Use this snapshot as the source of truth for exact OHLCV, price-level, and "
    "indicator-value claims. If another tool output conflicts with it, flag the "
    "discrepancy rather than inventing a reconciled number. Do not claim historical "
    "validation, support/resistance bounces, or exact percentage moves unless directly "
    "supported by tool output with concrete dates and prices."
)


def build_verified_market_snapshot(
    symbol: str,
    curr_date: str,
    data: Any,
    *,
    look_back_days: int = 30,
    indicators: Iterable[str] | None = None,
) -> str:
    """Deterministic ground-truth markdown snapshot for the technical analyst.

    Renders the latest OHLCV row on or before ``curr_date``, the indicator values
    at that row, and the recent closes, followed by the instruction telling the
    analyst to treat it as authoritative.

    Raises ``ValueError`` when no usable row exists on or before ``curr_date``.
    """
    df = _as_of_cutoff(normalize_ohlcv_frame(data), curr_date)
    if df.empty:
        raise ValueError(f"No OHLCV rows on or before {curr_date} for {symbol}.")

    # Raw prices come from `df`; indicators from the wrapped (lowercased) frame.
    selected = tuple(indicators or DEFAULT_INDICATORS)
    rendered: dict[str, str] = {}
    try:
        stock_df = _wrap(df)
    except Exception as exc:  # noqa: BLE001 — still emit the OHLCV half of the snapshot
        stock_df = None
        rendered = {name: f"N/A ({type(exc).__name__})" for name in selected}
    if stock_df is not None:
        for name in selected:
            try:
                stock_df[name]  # triggers the stockstats calculation
                rendered[name] = _fmt(_to_float(stock_df.iloc[-1][name]))
            except Exception as exc:  # noqa: BLE001 — one bad indicator, not the snapshot
                rendered[name] = f"N/A ({type(exc).__name__})"

    latest = df.iloc[-1]
    window = max(1, min(int(look_back_days), _MAX_LOOK_BACK_ROWS))
    recent = df.tail(window)

    lines = [
        f"## Verified market data snapshot for {str(symbol).upper()}",
        "",
        f"- Requested analysis date: {curr_date}",
        f"- Latest trading row used: {_fmt(latest['Date'])}",
        f"- Rows in verified window: {len(df)}",
        "- Rows after the requested analysis date are excluded before verification.",
        "",
        "### Latest verified OHLCV row",
        "",
        "| Field | Value |",
        "|---|---:|",
    ]
    for field in _PRICE_COLUMNS:
        lines.append(f"| {field} | {_fmt(latest.get(field))} |")

    lines += [
        "",
        "### Verified technical indicators (latest row)",
        "",
        "| Indicator | Value |",
        "|---|---:|",
    ]
    for name in selected:
        lines.append(f"| {name} | {rendered.get(name, 'N/A')} |")

    lines += [
        "",
        f"### Recent verified closes (last {len(recent)} rows)",
        "",
        "| Date | Close |",
        "|---|---:|",
    ]
    for _, row in recent.iterrows():
        lines.append(f"| {_fmt(row['Date'])} | {_fmt(row.get('Close'))} |")

    lines += ["", SNAPSHOT_INSTRUCTION]
    return "\n".join(lines)


__all__ = [
    "DEFAULT_INDICATORS",
    "INDICATOR_GUIDANCE",
    "SNAPSHOT_INSTRUCTION",
    "build_verified_market_snapshot",
    "compute_indicators",
    "format_indicator_guidance",
    "indicator_guidance",
    "normalize_ohlcv_frame",
    "price_indicators",
]
