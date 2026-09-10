"""Unit tests for dependency-free source credibility scoring."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from quorum.domain.credibility import aggregate_credibility, score_sources

pytestmark = pytest.mark.unit

_TODAY = datetime.now(UTC).date().isoformat()


def _sample_state() -> dict:
    return {
        "fundamentals_data": {
            "sec_filings": {
                "filings_10k": [
                    {
                        "form_type": "10-K",
                        "filing_date": _TODAY,
                        "filing_url": "https://www.sec.gov/edgar/aapl-10k",
                    }
                ],
                "filings_10q": [],
            }
        },
        "news_data": {
            "articles": [
                {
                    "title": "Apple beats earnings expectations",
                    "url": "https://www.reuters.com/markets/apple",
                    "published_date": _TODAY,
                    "summary": "Quarterly results topped analyst estimates.",
                }
            ]
        },
        "sentiment_data": {
            "reddit_posts": [
                {
                    "title": "AAPL to the moon, guaranteed gains!!!",
                    "subreddit": "wallstreetbets",
                    "score": 12,
                    "created_utc": datetime.now(UTC).timestamp(),
                    "url": "https://reddit.com/r/wallstreetbets/x",
                    "selftext_excerpt": "yolo calls",
                }
            ],
            "stocktwits_messages": [
                {"body": "moon soon", "sentiment": "Bullish", "created_at": _TODAY, "username": "a"}
            ],
        },
    }


def test_returns_list_of_dicts_with_expected_keys():
    scored = score_sources(_sample_state())
    assert isinstance(scored, list) and scored
    required = {
        "authority",
        "recency",
        "corroboration",
        "bias",
        "credibility",
        "source_type",
        "label",
    }
    for item in scored:
        assert required.issubset(item.keys())


def test_all_dimensions_in_unit_range():
    scored = score_sources(_sample_state())
    for item in scored:
        for dim in ("authority", "recency", "corroboration", "bias", "credibility"):
            assert 0.0 <= item[dim] <= 1.0, f"{dim} out of range: {item[dim]}"


def test_sec_outranks_news_outranks_social():
    scored = score_sources(_sample_state())
    by_type: dict[str, float] = {}
    for item in scored:
        by_type.setdefault(item["source_type"], item["credibility"])
    assert "sec_filing" in by_type and "news" in by_type and "social" in by_type
    assert by_type["sec_filing"] > by_type["news"] > by_type["social"]


def test_works_with_llm_none_and_no_api_key():
    scored = score_sources(_sample_state(), llm=None)
    assert scored
    assert all(item["credibility"] >= 0 for item in scored)


def test_empty_payload_returns_empty_list():
    assert score_sources({}) == []
    assert score_sources({"news_data": {"articles": []}}) == []
    assert score_sources("not a dict") == []  # type: ignore[arg-type]


def test_aggregate_credibility():
    scored = score_sources(_sample_state())
    agg = aggregate_credibility(scored)
    assert agg is not None and 0.0 <= agg <= 1.0
    assert aggregate_credibility([]) is None


def test_recent_news_scores_higher_recency_than_old():
    old_state = {
        "news_data": {
            "articles": [
                {
                    "title": "Old news",
                    "url": "https://reuters.com/a",
                    "published_date": "2010-01-01",
                }
            ]
        }
    }
    new_state = {
        "news_data": {
            "articles": [
                {"title": "Fresh news", "url": "https://reuters.com/b", "published_date": _TODAY}
            ]
        }
    }
    old = score_sources(old_state)[0]
    new = score_sources(new_state)[0]
    assert new["recency"] > old["recency"]


def test_bare_news_payload_supported():
    scored = score_sources(
        {"articles": [{"title": "x", "url": "https://reuters.com/x", "published_date": _TODAY}]}
    )
    assert scored and scored[0]["source_type"] == "news"


def test_quorum_evidence_items_scored_by_id():
    scored = score_sources(
        {
            "evidence": [
                {
                    "id": "ev-sec",
                    "source_type": "sec_edgar",
                    "source_ref": "sec:10k",
                    "content": "Item 7 MD&A revenue grew.",
                    "span": "10-K Item 7",
                    "metadata": {"filing_date": _TODAY},
                },
                {
                    "id": "ev-social",
                    "source_type": "social",
                    "source_ref": "social:reddit:1",
                    "content": "moon yolo guaranteed",
                    "metadata": {"stub": True, "platform": "reddit"},
                },
            ]
        }
    )
    ids = {row["evidence_id"]: row["credibility"] for row in scored if row.get("evidence_id")}
    assert ids["ev-sec"] > ids["ev-social"]
