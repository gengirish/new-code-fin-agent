"""Shared helpers for multi-source news ingestion."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any
from urllib.parse import urlparse

_TAG_RE = re.compile(r"<[^>]+>")

# Domain → authority score for future credibility scoring (SEC > major news > generic).
_MAJOR_OUTLET_AUTHORITY: dict[str, float] = {
    "reuters.com": 0.95,
    "apnews.com": 0.92,
    "bloomberg.com": 0.95,
    "wsj.com": 0.93,
    "ft.com": 0.92,
    "cnbc.com": 0.85,
    "nytimes.com": 0.88,
    "washingtonpost.com": 0.85,
    "bbc.com": 0.88,
    "bbc.co.uk": 0.88,
    "finance.yahoo.com": 0.75,
    "yahoo.com": 0.70,
}
_DEFAULT_AUTHORITY = 0.60


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = unescape(value)
    text = _TAG_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_published_at(value: str | int | float | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (TypeError, ValueError, OSError):
            return None
    text = str(value).strip()
    if not text:
        return None
    iso_text = text.replace("Z", "+00:00") if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso_text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError, IndexError):
        return None


def since_passes(published: datetime | None, since: datetime | None) -> bool:
    if since is None or published is None:
        return True
    since_utc = since if since.tzinfo else since.replace(tzinfo=UTC)
    return published >= since_utc


def extract_domain(url: str) -> str:
    if not url:
        return ""
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def authority_score_for_url(url: str, outlet: str = "") -> float:
    domain = extract_domain(url)
    if domain in _MAJOR_OUTLET_AUTHORITY:
        return _MAJOR_OUTLET_AUTHORITY[domain]
    outlet_lower = outlet.lower()
    for key, score in _MAJOR_OUTLET_AUTHORITY.items():
        label = key.split(".")[0]
        if label in outlet_lower or key in outlet_lower:
            return score
    return _DEFAULT_AUTHORITY


def dedupe_key(article: dict[str, Any]) -> str:
    url = (article.get("url") or "").strip().lower().rstrip("/")
    if url:
        return f"url:{url}"
    title = clean_text(article.get("title")).lower()
    return f"title:{title}" if title else ""


def dedupe_articles(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for article in articles:
        key = dedupe_key(article)
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(article)
    return unique


def article_mentions_ticker(article: dict[str, Any], ticker: str) -> bool:
    needle = ticker.upper()
    haystack = " ".join(
        [
            clean_text(article.get("title")),
            clean_text(article.get("description")),
        ]
    ).upper()
    return needle in haystack


def format_published_at(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
