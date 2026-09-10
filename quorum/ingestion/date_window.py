"""Shared point-in-time window rules — keeps present-day data out of past-dated runs.

Quorum runs analyses with a ``trade_date`` that may be in the past (evals,
backtests, calibration). Every source that returns dated content must trim it to
the analysis window, and every source that returns *undated* present-day content
(vendor "company overview" blobs) must withhold it for a past-dated run. The
rules live here so a new source cannot reintroduce a leak by inventing its own:

* timestamps are normalized to UTC before comparison,
* the upper bound is exclusive at midnight after ``end``, so the requested end
  date is inclusive but nothing stamped after it can slip in,
* an undated item is kept only when the window reaches the present, since in a
  backtest we cannot prove it is not future,
* vendor OHLCV whose newest bar sits far before the requested end date is
  treated as no-data rather than as prices.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

# A vendor's newest OHLCV row this many calendar days before the requested date
# is treated as stale. Generous enough to span a long holiday weekend, tight
# enough to catch the year-old partial frames vendors occasionally return.
MAX_OHLCV_STALE_DAYS = 10

__all__ = [
    "MAX_OHLCV_STALE_DAYS",
    "in_window",
    "is_known_by",
    "is_stale_ohlcv",
    "parse_as_of",
    "to_utc",
    "withhold_live_profile",
]


def to_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware; a naive value is assumed to be UTC."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def parse_as_of(value: str | date | datetime | None) -> date | None:
    """Coerce an as-of value (ISO string, date, datetime) to a plain date."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return to_utc(value).date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def in_window(pub_dt: datetime | None, start_dt: datetime, end_dt: datetime) -> bool:
    """Whether an item belongs in the half-open window ``[start, end + 1 day)``.

    ``pub_dt`` None means undated: kept only when the window reaches the present,
    because a backtest cannot prove an undated item is not future.
    """
    end = to_utc(end_dt)
    if pub_dt is not None:
        return to_utc(start_dt) <= to_utc(pub_dt) < end + timedelta(days=1)
    return end >= datetime.now(UTC) - timedelta(days=1)


def is_known_by(published: str | date | datetime | None, as_of: date | None) -> bool:
    """Whether dated content was already published by the run's as-of date.

    The upper-bound half of :func:`in_window`, for sources that fetch "recent"
    content with no lower bound — news and social. ``as_of`` None means a live
    run: everything passes. An item whose timestamp cannot be parsed is treated
    as undated and kept only for a live run, because a backtest cannot prove it
    is not future.
    """
    if as_of is None:
        return True
    published_date = parse_as_of(published)
    return published_date is not None and published_date <= as_of


def is_stale_ohlcv(
    latest_bar: date | None,
    requested_end: date | None,
    *,
    max_stale_days: int = MAX_OHLCV_STALE_DAYS,
) -> bool:
    """Whether the newest returned bar is implausibly far before the requested end.

    Weekends and holidays must not trip this, hence the trading-day slack. An
    empty frame (``latest_bar`` None) is left to the caller's no-data handling —
    this guards only the dangerous case of present-but-stale rows being
    formatted into a report as if they were current prices.
    """
    if latest_bar is None or requested_end is None:
        return False
    return (requested_end - latest_bar).days > max_stale_days


def withhold_live_profile(curr_date: str | date | None, label: str) -> str | None:
    """Notice to serve instead of a live-only company profile, or None to serve it.

    Vendor "company overview" data carries no historical vintage — not even name,
    sector and industry, which move when a company renames or is reclassified —
    so serving it into a run dated in the past leaks post-decision information.
    Every fundamentals vendor withholds on this rule, so switching between them
    cannot reintroduce the leak.
    """
    as_of = parse_as_of(curr_date)
    if as_of is None:
        return None
    today = datetime.now(UTC).date()
    if as_of >= today:
        return None
    return (
        f"Live company-profile fundamentals for {label} are withheld for "
        f"{as_of.isoformat()}. This vendor serves only present-day values "
        f"({today.isoformat()}) with no historical vintage: market cap, "
        f"valuation multiples, the 52-week range and TTM income move with "
        f"today's quote, and even the name, sector and industry reflect today "
        f"rather than {as_of.isoformat()} (companies rename and get "
        f"reclassified). Serving them would put post-decision information into "
        f"a {as_of.isoformat()} analysis. Point-in-time fundamentals for "
        f"{as_of.isoformat()} are available from the SEC balance sheet, income "
        f"statement, and cash flow filings dated on or before that date."
    )
