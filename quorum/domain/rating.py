"""Shared 5-tier rating vocabulary and a deterministic heuristic parser.

The same five-tier scale (Buy, Overweight, Hold, Underweight, Sell) is used by
the research/debate synthesis and the Portfolio Manager (final position
decision). Centralising it here avoids drift between call sites.

This module is intentionally dependency-free (stdlib only) so it can be imported
anywhere — domain, agents, evals — without pulling in LangChain, SQLAlchemy, or
network clients.
"""

from __future__ import annotations

import re

# Canonical, ordered 5-tier scale (most bullish to most bearish).
RATINGS_5_TIER: tuple[str, ...] = (
    "Buy",
    "Overweight",
    "Hold",
    "Underweight",
    "Sell",
)

_RATING_SET = {r.lower() for r in RATINGS_5_TIER}

# Matches "Rating: X" / "rating - X" / "Rating: **X**" — tolerates markdown
# bold wrappers and either a colon or hyphen separator.
_RATING_LABEL_RE = re.compile(r"rating.*?[:\-][\s*]*(\w+)", re.IGNORECASE)

# 3-tier transaction directions the trader / memory layer understand.
_BUY_TIERS = {"buy", "overweight", "strong buy"}
_SELL_TIERS = {"sell", "underweight", "strong sell"}


def parse_rating(text: str, default: str = "Hold") -> str:
    """Heuristically extract a 5-tier rating from prose text.

    Two-pass strategy:

    1. Look for an explicit ``Rating: X`` label (tolerant of markdown bold and a
       colon or hyphen separator).
    2. Fall back to the first 5-tier rating word found anywhere in the text.

    Returns a Title-cased rating string, or ``default`` when no rating word
    appears at all.
    """
    for line in text.splitlines():
        m = _RATING_LABEL_RE.search(line)
        if m and m.group(1).lower() in _RATING_SET:
            return m.group(1).capitalize()

    for line in text.splitlines():
        for word in line.lower().split():
            clean = word.strip("*:.,")
            if clean in _RATING_SET:
                return clean.capitalize()

    return default


def rating_to_action(rating: str) -> str:
    """Collapse a 5-tier rating into a 3-tier transaction action.

    Buy / Overweight / Strong Buy -> ``"buy"``
    Sell / Underweight / Strong Sell -> ``"sell"``
    Hold (and anything unrecognised) -> ``"hold"``

    Case- and whitespace-insensitive so it accepts enum values ("overweight"),
    parser output ("Overweight"), or free text ("  Strong Buy ") alike.
    """
    normalized = str(rating).strip().lower()
    if normalized in _BUY_TIERS:
        return "buy"
    if normalized in _SELL_TIERS:
        return "sell"
    return "hold"
