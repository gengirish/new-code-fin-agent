"""When an evidence row's content became public — the point-in-time key for evidence.

``evidence.retrieved_at`` is when Quorum fetched a row, which says nothing about
when the underlying fact was published: a fetch today returns last month's
filings and this morning's headlines alike. A past-dated run (backtest, eval,
calibration) must only see content published on or before its as-of date, so
every row needs a publication time. Sources record it in metadata under
different keys; this module is the single place that knows them.

Rules mirror ``quorum/ingestion/date_window.py``:

* timestamps are normalized to UTC; a date-only value means midnight UTC,
* the as-of date is inclusive — the cutoff is the last instant of that UTC day,
* undated news/social is withheld from a past-dated run (we cannot prove it is
  not future); other undated rows (a quote snapshot) are known by their fetch time.

Pure: no I/O, no ORM, safe to import from ingestion, repositories and migrations.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from email.utils import parsedate_to_datetime
from typing import Any

__all__ = [
    "UNDATED_WITHHELD_SOURCE_TYPES",
    "end_of_day_utc",
    "evidence_published_at",
    "is_known_as_of",
    "parse_timestamp",
]

_NEWS_TYPES = frozenset({"news", "news_aggregator", "transcripts"})
_SOCIAL_TYPES = frozenset({"social", "reddit", "stocktwits"})
_SEC_TYPES = frozenset({"sec_edgar", "sec_filing", "sec"})
_PRICE_TYPES = frozenset({"yahoo_finance", "price", "market"})

# Source types whose undated rows are "recent" feeds of unknown vintage.
UNDATED_WITHHELD_SOURCE_TYPES = _NEWS_TYPES | _SOCIAL_TYPES

_KEYS_BY_TYPE: dict[frozenset[str], tuple[str, ...]] = {
    _NEWS_TYPES: ("published_at", "published_at_raw"),
    _SOCIAL_TYPES: ("posted_at", "created_at", "created_utc"),
    _SEC_TYPES: ("filing_date", "filed_at"),
    _PRICE_TYPES: ("date",),
}
# Tried for unknown source types, and after the type-specific keys.
_GENERIC_KEYS = ("published_at", "posted_at", "created_at", "filing_date", "filed_at", "date")


def parse_timestamp(value: Any) -> datetime | None:
    """Parse ISO datetimes/dates, unix seconds or RFC 2822 strings into UTC."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=UTC)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00") if text.endswith("Z") else text)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def evidence_published_at(source_type: str, metadata: Mapping[str, Any] | None) -> datetime | None:
    """Publication time of an evidence row from its metadata, or None if undated."""
    if not metadata:
        return None
    kind = (source_type or "").lower()
    keys: tuple[str, ...] = ()
    for types, type_keys in _KEYS_BY_TYPE.items():
        if kind in types:
            keys = type_keys
            break
    for key in (*keys, *_GENERIC_KEYS):
        parsed = parse_timestamp(metadata.get(key))
        if parsed is not None:
            return parsed
    return None


def end_of_day_utc(as_of: date) -> datetime:
    """Inclusive cutoff for an as-of date: the last instant of that UTC day."""
    return datetime.combine(as_of, time.max, tzinfo=UTC)


def is_known_as_of(
    *,
    source_type: str,
    published_at: datetime | None,
    retrieved_at: datetime | None,
    as_of: datetime | None,
) -> bool:
    """Whether a row could have been known at ``as_of`` (None = live run: always)."""
    if as_of is None:
        return True
    cutoff = parse_timestamp(as_of)
    if published_at is not None:
        return parse_timestamp(published_at) <= cutoff
    if (source_type or "").lower() in UNDATED_WITHHELD_SOURCE_TYPES:
        return False
    return retrieved_at is not None and parse_timestamp(retrieved_at) <= cutoff
