"""Unit tests for dependency-free contradiction detector."""

from __future__ import annotations

import pytest

from quorum.domain.contradictions import find_contradictions

pytestmark = pytest.mark.unit

_VALID_BANDS = {"high", "medium", "low"}


def test_returns_tuple_of_list_and_band():
    contradictions, band = find_contradictions({})
    assert isinstance(contradictions, list)
    assert band in _VALID_BANDS


def test_flags_bull_vs_bear_thesis():
    state = {
        "bull_thesis": "Strong growth and upside; we would buy and accumulate on momentum.",
        "bear_thesis": "Overvalued with downside risk; sell into weakness as growth declines.",
    }
    contradictions, band = find_contradictions(state)
    topics = [row["topic"] for row in contradictions]
    assert "Bull vs Bear thesis" in topics
    assert band in _VALID_BANDS
    for row in contradictions:
        assert set(row.keys()) == {"topic", "side_a", "side_b", "severity"}
        assert row["severity"] in {"high", "medium", "low"}


def test_flags_sentiment_vs_technical_disagreement():
    state = {
        "sentiment_report": "Sentiment is strongly bullish; optimistic retail buying and rally.",
        "technical_report": "Technicals are bearish: clear downtrend, breakdown, sell signal.",
    }
    contradictions, _ = find_contradictions(state)
    topics = [row["topic"] for row in contradictions]
    assert any("Sentiment" in topic and "Technical" in topic for topic in topics)


def test_no_contradictions_when_aligned_gives_higher_confidence():
    aligned = {
        "sentiment_report": "Bullish and strong upside.",
        "technical_report": "Bullish uptrend with momentum.",
        "news_report": "Positive growth catalysts.",
        "source_credibility": [{"credibility": 0.85}, {"credibility": 0.8}],
    }
    contradictions, band = find_contradictions(aligned)
    assert all(row["topic"] != "Bull vs Bear thesis" for row in contradictions)
    assert band == "high"


def test_low_credibility_and_conflict_lowers_band():
    state = {
        "bull_thesis": "Strong buy, huge upside, accumulate aggressively now.",
        "bear_thesis": "Strong sell, severe downside, overvalued, recession risk.",
        "sentiment_report": "Extremely bullish euphoria, rally, momentum, strong buy.",
        "technical_report": "Extremely bearish breakdown, downtrend, sell, weak, decline.",
        "source_credibility": [{"credibility": 0.2}, {"credibility": 0.25}],
    }
    contradictions, band = find_contradictions(state)
    assert contradictions
    assert band in {"low", "medium"}


def test_works_with_llm_none():
    contradictions, band = find_contradictions(
        {"bull_thesis": "buy upside", "bear_thesis": "sell downside"},
        llm=None,
    )
    assert isinstance(contradictions, list)
    assert band in _VALID_BANDS


def test_social_vs_technical_contradiction():
    state = {
        "technical_report": "Bearish: downtrend, breakdown, sell signal, weak.",
        "sentiment_data": {
            "stocktwits_messages": [
                {"sentiment": "Bullish"},
                {"sentiment": "Bullish"},
                {"sentiment": "Bullish"},
            ]
        },
    }
    contradictions, _ = find_contradictions(state)
    topics = [row["topic"] for row in contradictions]
    assert "Social sentiment vs technicals" in topics


def test_non_dict_input_is_safe():
    contradictions, band = find_contradictions("nope")  # type: ignore[arg-type]
    assert contradictions == [] and band == "low"


def test_quorum_summary_field_names():
    state = {
        "fundamentals_summary": "Strong beat and growth.",
        "technical_summary": "Bearish downtrend and sell pressure.",
    }
    contradictions, _ = find_contradictions(state)
    topics = [row["topic"] for row in contradictions]
    assert any("Fundamentals" in topic and "Technical" in topic for topic in topics)
