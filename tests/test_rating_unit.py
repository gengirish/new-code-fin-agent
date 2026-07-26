"""Unit tests for the dependency-free 5-tier rating parser and action mapping."""

from __future__ import annotations

import pytest
from quorum.domain.rating import RATINGS_5_TIER, parse_rating, rating_to_action


def test_ratings_5_tier_order():
    assert RATINGS_5_TIER == ("Buy", "Overweight", "Hold", "Underweight", "Sell")


@pytest.mark.parametrize("tier", RATINGS_5_TIER)
def test_each_tier_parses_from_explicit_label(tier: str):
    assert parse_rating(f"Rating: {tier}\nsupporting prose here") == tier


def test_explicit_rating_label():
    assert parse_rating("Rating: Buy\nSome more text") == "Buy"


def test_explicit_rating_label_overweight():
    assert parse_rating("The final Rating: Overweight here") == "Overweight"


def test_bold_markdown_rating():
    assert parse_rating("**Rating**: **Sell**\nthesis...") == "Sell"


def test_hyphen_separator():
    assert parse_rating("rating - Underweight") == "Underweight"


def test_messy_prefixed_text_parses():
    assert parse_rating("### Final Rating:   **Buy**  \n\nrest of report") == "Buy"


def test_fallback_word_scan():
    # No explicit label, but a rating word appears in prose.
    text = "After weighing both sides we would Overweight this name."
    assert parse_rating(text) == "Overweight"


def test_default_hold_when_no_rating():
    assert parse_rating("No directional vocabulary present at all.") == "Hold"


def test_unknown_text_falls_back_to_hold():
    assert parse_rating("") == "Hold"
    assert parse_rating("lorem ipsum dolor sit amet") == "Hold"


def test_custom_default():
    assert parse_rating("nothing here", default="Buy") == "Buy"


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("Buy", "buy"),
        ("Overweight", "buy"),
        ("Strong Buy", "buy"),
        ("Hold", "hold"),
        ("Sell", "sell"),
        ("Underweight", "sell"),
        ("Strong Sell", "sell"),
    ],
)
def test_rating_to_action_every_tier(rating: str, expected: str):
    assert rating_to_action(rating) == expected


def test_rating_to_action_is_case_and_whitespace_insensitive():
    assert rating_to_action("  overweight ") == "buy"
    assert rating_to_action("UNDERWEIGHT") == "sell"
    assert rating_to_action("hOlD") == "hold"


def test_rating_to_action_unknown_defaults_to_hold():
    assert rating_to_action("gibberish") == "hold"
    assert rating_to_action("") == "hold"


def test_parse_then_action_roundtrip():
    # parse_rating output must always map cleanly through rating_to_action.
    for tier in RATINGS_5_TIER:
        parsed = parse_rating(f"Rating: {tier}")
        assert rating_to_action(parsed) in {"buy", "hold", "sell"}
