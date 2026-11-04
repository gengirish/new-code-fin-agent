"""Multi-dimensional source credibility scoring — pure functions, stub-safe."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from quorum.domain.evidence_time import evidence_published_at as published_at_for

_WEIGHTS: dict[str, float] = {
    "authority": 0.40,
    "recency": 0.20,
    "corroboration": 0.20,
    "bias": 0.20,
}

_TYPE_AUTHORITY: dict[str, float] = {
    "sec_filing": 0.95,
    "sec_edgar": 0.95,
    "news": 0.65,
    "social": 0.30,
    "yahoo_finance": 0.55,
    "market_data": 0.55,
}

_MAJOR_NEWS_DOMAINS: tuple[str, ...] = (
    "reuters.com",
    "bloomberg.com",
    "wsj.com",
    "ft.com",
    "ap.org",
    "apnews.com",
    "cnbc.com",
    "bbc.com",
    "nytimes.com",
    "marketwatch.com",
    "barrons.com",
    "forbes.com",
    "economist.com",
)

_BLOG_DOMAINS: tuple[str, ...] = (
    "medium.com",
    "substack.com",
    "blogspot.",
    "wordpress.",
    "seekingalpha.com",
    "fool.com",
    "investorplace.com",
)

_BIAS_KEYWORDS: tuple[str, ...] = (
    "shocking",
    "you won't believe",
    "must see",
    "conspiracy",
    "fake news",
    "exclusive",
    "skyrocket",
    "to the moon",
    "guaranteed",
    "explodes",
    "crash",
    "plummet",
    "moon",
    "yolo",
)

_WORD_RE = re.compile(r"\w+")


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 3)


def _domain(url: str) -> str:
    if not url:
        return ""
    match = re.search(r"https?://([^/]+)", url.lower())
    host = match.group(1) if match else url.lower()
    return re.sub(r"^www\.", "", host)


def _label(credibility: float) -> str:
    if credibility >= 0.8:
        return "High"
    if credibility >= 0.6:
        return "Medium"
    if credibility >= 0.4:
        return "Low"
    return "Very Low"


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (ValueError, OSError, OverflowError):
            return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{9,13}", text):
        try:
            secs = float(text)
            if len(text) >= 13:
                secs /= 1000.0
            return datetime.fromtimestamp(secs, tz=UTC)
        except (ValueError, OSError, OverflowError):
            return None
    cleaned = text.replace("Z", "+00:00")
    for parser in (
        lambda x: datetime.fromisoformat(x),
        lambda x: datetime.strptime(x[:10], "%Y-%m-%d"),
    ):
        try:
            dt = parser(cleaned)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except (ValueError, TypeError):
            continue
    return None


# Recency for items dated after the run's as-of date: they cannot legitimately exist at
# decision time (look-ahead leakage), so they must never be rewarded as "fresh".
_FUTURE_RECENCY = 0.0
# Tolerance for clock skew / timezone rounding before an item counts as "future".
_FUTURE_TOLERANCE = timedelta(hours=1)


def resolve_as_of(value: Any = None) -> datetime:
    """Return the reference instant for recency scoring.

    ``value`` is typically the run's ``trade_date``. A date-only string (``YYYY-MM-DD``) is
    treated as the *end* of that day so same-day evidence is not flagged as future. Falls back
    to ``datetime.now(UTC)`` when missing or unparseable (back-compat).
    """
    if value is None or value == "":
        return datetime.now(UTC)
    dt = _parse_dt(value)
    if dt is None:
        return datetime.now(UTC)
    if isinstance(value, str) and re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\s*", value):
        dt = dt + timedelta(days=1) - timedelta(microseconds=1)
    return dt


def evidence_published_at(item: dict[str, Any]) -> datetime | None:
    """Best-effort publication timestamp for an evidence row / EvidenceItem dict."""
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    return published_at_for(str(item.get("source_type") or ""), metadata)


def _score_recency(published: Any, *, now: datetime | None = None) -> float:
    """Score freshness relative to ``now`` (the run's as-of instant; defaults to wall clock)."""
    dt = _parse_dt(published)
    if dt is None:
        return 0.5
    now = now or datetime.now(UTC)
    if dt > now + _FUTURE_TOLERANCE:
        return _FUTURE_RECENCY
    age_days = max(0.0, (now - dt).total_seconds() / 86400.0)
    if age_days <= 2:
        return 0.98
    if age_days <= 7:
        return 0.90
    if age_days <= 30:
        return 0.78
    if age_days <= 90:
        return 0.62
    if age_days <= 365:
        return 0.45
    return 0.25


def _score_bias(text: str, source_type: str) -> float:
    score = 0.75
    if source_type in {"sec_filing", "sec_edgar"}:
        score = 0.90
    elif source_type == "social":
        score = 0.45
    lowered = (text or "").lower()
    hits = sum(1 for kw in _BIAS_KEYWORDS if kw in lowered)
    score -= 0.1 * hits
    return _clamp(score)


def _normalize_source_type(source_type: str) -> str:
    lowered = (source_type or "news").lower()
    if lowered in {"sec_edgar", "sec_filing"}:
        return "sec_filing"
    if lowered in {"yahoo_finance", "market_data"}:
        return "yahoo_finance"
    return lowered


def _score_authority(source_type: str, url: str, metadata: dict[str, Any]) -> float:
    normalized = _normalize_source_type(source_type)
    preset = metadata.get("authority_score")
    if isinstance(preset, (int, float)):
        return _clamp(float(preset))
    score = _TYPE_AUTHORITY.get(normalized, _TYPE_AUTHORITY.get(source_type, 0.5))
    if normalized in {"news", "yahoo_finance"}:
        host = _domain(url)
        if host:
            if any(domain in host for domain in _MAJOR_NEWS_DOMAINS):
                score = 0.85
            elif any(domain in host for domain in _BLOG_DOMAINS):
                score = 0.40
    return _clamp(score)


def _normalize_text(*parts: Any) -> str:
    return " ".join(str(part) for part in parts if part)


def _collect_raw_sources(data: dict[str, Any]) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    news_data = data.get("news_data") if isinstance(data.get("news_data"), dict) else None
    sentiment_data = (
        data.get("sentiment_data") if isinstance(data.get("sentiment_data"), dict) else None
    )
    fundamentals = (
        data.get("fundamentals_data") if isinstance(data.get("fundamentals_data"), dict) else None
    )

    if news_data is None and isinstance(data.get("articles"), list):
        news_data = data
    if sentiment_data is None and (
        isinstance(data.get("reddit_posts"), list)
        or isinstance(data.get("stocktwits_messages"), list)
    ):
        sentiment_data = data
    if fundamentals is None and isinstance(data.get("sec_filings"), dict):
        fundamentals = data

    if news_data:
        for art in news_data.get("articles") or []:
            if not isinstance(art, dict):
                continue
            sources.append(
                {
                    "source_type": "news",
                    "title": art.get("title") or art.get("headline") or "Untitled article",
                    "url": art.get("url") or art.get("link") or "",
                    "published": art.get("published_date")
                    or art.get("published")
                    or art.get("date"),
                    "_text": _normalize_text(
                        art.get("title"), art.get("summary"), art.get("snippet")
                    ),
                }
            )

    if sentiment_data:
        for post in sentiment_data.get("reddit_posts") or []:
            if not isinstance(post, dict):
                continue
            sub = post.get("subreddit") or "reddit"
            sources.append(
                {
                    "source_type": "social",
                    "title": post.get("title") or "Reddit post",
                    "url": post.get("url") or "",
                    "published": post.get("created_utc"),
                    "platform": f"r/{sub}",
                    "_text": _normalize_text(post.get("title"), post.get("selftext_excerpt")),
                }
            )
        for msg in sentiment_data.get("stocktwits_messages") or []:
            if not isinstance(msg, dict):
                continue
            body = msg.get("body") or "StockTwits message"
            sources.append(
                {
                    "source_type": "social",
                    "title": body[:80],
                    "url": "",
                    "published": msg.get("created_at"),
                    "platform": "stocktwits",
                    "_text": _normalize_text(body),
                }
            )

    if fundamentals:
        sec = fundamentals.get("sec_filings")
        if isinstance(sec, dict):
            for bucket in ("filings_10k", "filings_10q"):
                for filing in sec.get(bucket) or []:
                    if not isinstance(filing, dict):
                        continue
                    form = filing.get("form_type") or filing.get("filing_type") or "SEC filing"
                    sources.append(
                        {
                            "source_type": "sec_filing",
                            "title": f"{form} filing",
                            "url": filing.get("filing_url")
                            or filing.get("document_url")
                            or filing.get("url")
                            or "",
                            "published": filing.get("filing_date") or filing.get("date"),
                            "_text": _normalize_text(form, filing.get("summary")),
                        }
                    )

    return sources


def evidence_item_to_raw(item: dict[str, Any]) -> dict[str, Any]:
    """Map a Quorum evidence row / EvidenceItem dict to a scorer raw record."""
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    source_type = str(item.get("source_type") or metadata.get("source_type") or "news")
    url = str(metadata.get("url") or item.get("source_ref") or "")
    published = published_at_for(source_type, metadata)
    return {
        "evidence_id": str(item.get("id") or item.get("evidence_id") or ""),
        "source_type": source_type,
        "title": metadata.get("title") or item.get("span") or source_type,
        "url": url,
        "published": published,
        "platform": metadata.get("platform") or metadata.get("source"),
        "stub": bool(metadata.get("stub")),
        "metadata": metadata,
        "_text": _normalize_text(item.get("content"), item.get("span"), metadata.get("title")),
    }


def _score_one(raw: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    source_type = str(raw.get("source_type") or "news")
    url = str(raw.get("url") or "")
    authority = _score_authority(source_type, url, metadata)
    recency = _score_recency(raw.get("published"), now=now)
    bias = _score_bias(str(raw.get("_text") or raw.get("title") or ""), source_type)
    corroboration = 0.5
    dims = {
        "authority": authority,
        "recency": recency,
        "corroboration": corroboration,
        "bias": bias,
    }
    credibility = _clamp(sum(dims[dimension] * _WEIGHTS[dimension] for dimension in dims))
    if raw.get("stub"):
        credibility = _clamp(credibility * 0.65)
    result = {
        "source_type": _normalize_source_type(source_type),
        "title": str(raw.get("title") or "Untitled")[:160],
        "url": url,
        "platform": raw.get("platform"),
        "authority": authority,
        "recency": recency,
        "corroboration": corroboration,
        "bias": bias,
        "credibility": credibility,
        "label": _label(credibility),
        "stub": bool(raw.get("stub")),
    }
    evidence_id = raw.get("evidence_id")
    if evidence_id:
        result["evidence_id"] = str(evidence_id)
    return result


def _apply_corroboration(scored: list[dict[str, Any]], raws: list[dict[str, Any]]) -> None:
    word_sets: list[set[str]] = []
    for raw in raws:
        text = str(raw.get("_text") or raw.get("title") or "").lower()
        word_sets.append({word for word in _WORD_RE.findall(text) if len(word) > 3})

    for index, item in enumerate(scored):
        overlaps = 0
        for other_index, other in enumerate(word_sets):
            if index == other_index:
                continue
            union = word_sets[index] | other
            if not union:
                continue
            inter = word_sets[index] & other
            if len(inter) / len(union) > 0.25:
                overlaps += 1
        item["corroboration"] = _clamp(0.5 + min(overlaps, 3) * 0.15) if overlaps >= 1 else 0.35
        dims = {key: item[key] for key in ("authority", "recency", "corroboration", "bias")}
        item["credibility"] = _clamp(sum(dims[key] * _WEIGHTS[key] for key in dims))
        if item.get("stub"):
            item["credibility"] = _clamp(item["credibility"] * 0.65)
        item["label"] = _label(item["credibility"])


def score_sources(
    state_or_data: dict[str, Any],
    llm: Any = None,
    *,
    as_of: Any = None,
) -> list[dict[str, Any]]:
    """Score sources from legacy payload shapes or Quorum ``evidence`` list.

    ``as_of`` (datetime or trade-date string) anchors recency; defaults to now.
    """
    if not isinstance(state_or_data, dict):
        return []

    raws = _collect_raw_sources(state_or_data)
    if not raws and isinstance(state_or_data.get("evidence"), list):
        raws = [
            evidence_item_to_raw(item)
            for item in state_or_data["evidence"]
            if isinstance(item, dict)
        ]
    if not raws:
        return []

    now = as_of if isinstance(as_of, datetime) else resolve_as_of(as_of)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    scored = [_score_one(raw, now=now) for raw in raws]
    _apply_corroboration(scored, raws)
    _ = llm
    scored.sort(key=lambda row: row["credibility"], reverse=True)
    return scored


def score_evidence_items(
    evidence: list[Any],
    *,
    as_of: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """Score Quorum evidence items; return detailed rows and id → credibility map.

    ``as_of`` is the run's trade / as-of date (defaults to now for back-compat).
    """
    payload: list[dict[str, Any]] = []
    for item in evidence:
        if hasattr(item, "model_dump"):
            payload.append(item.model_dump())
        elif isinstance(item, dict):
            payload.append(item)
    scored = score_sources({"evidence": payload}, as_of=as_of)
    scores = {
        str(row["evidence_id"]): float(row["credibility"])
        for row in scored
        if row.get("evidence_id")
    }
    return scored, scores


def aggregate_credibility(scored: list[dict[str, Any]]) -> float | None:
    if not scored:
        return None
    return round(sum(row.get("credibility", 0.0) for row in scored) / len(scored), 3)


__all__ = [
    "aggregate_credibility",
    "evidence_item_to_raw",
    "evidence_published_at",
    "resolve_as_of",
    "score_evidence_items",
    "score_sources",
]
