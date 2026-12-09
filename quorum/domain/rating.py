"""Shared 5-tier rating vocabulary and a deterministic heuristic parser.

The same five-tier scale (Buy, Overweight, Hold, Underweight, Sell) is used by
the research/debate synthesis and the Portfolio Manager (final position
decision). Centralising it here avoids drift between call sites.

This module is intentionally dependency-free (stdlib only) so it can be imported
anywhere — domain, agents, evals — without pulling in LangChain, SQLAlchemy, or
network clients.
"""

from __future__ import annotations

import math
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


# --- p_outperform: the scoreable forecast --------------------------------------------
#
# The PM emits ``p_outperform``: the probability that the ticker beats its benchmark
# (``outcomes.benchmark_symbol``) over the 3-month horizon (``HORIZON_DELTAS["3m"]``).
# Conviction stays the UI-facing number; this is the number we score.

P_OUTPERFORM_HORIZON = "3m"
P_OUTPERFORM_MIN = 0.01
P_OUTPERFORM_MAX = 0.99
# A HOLD is "no edge": a forecast further than this from 0.5 contradicts it.
HOLD_P_TOLERANCE = 0.2

# Stable flag vocabulary persisted on ``decisions.p_outperform_flags``.
FLAG_MISSING = "missing"
FLAG_INVALID = "invalid"
FLAG_CLAMPED = "clamped"
FLAG_INCONSISTENT = "inconsistent_with_rating"
FLAG_STUB = "stub"

_STUB_P_BY_RATING = {
    "buy": 0.65,
    "overweight": 0.58,
    "hold": 0.5,
    "underweight": 0.42,
    "sell": 0.35,
}


def normalize_p_outperform(raw: object, rating: str) -> tuple[float | None, list[str]]:
    """Validate a raw ``p_outperform`` and flag, never silently change, its meaning.

    * Missing or non-numeric / non-finite input yields ``(None, [flag])``. A forecast the
      model did not make is never invented; the decision is simply unscoreable.
    * A value outside ``[P_OUTPERFORM_MIN, P_OUTPERFORM_MAX]`` is clamped (so log loss
      stays finite) and flagged ``clamped``.
    * A value on the wrong side of 0.5 for the rating (BUY/OVERWEIGHT below 0.5,
      SELL/UNDERWEIGHT above it, HOLD further than ``HOLD_P_TOLERANCE`` from it) is kept
      as emitted and flagged ``inconsistent_with_rating``.
    """
    if raw is None:
        return None, [FLAG_MISSING]
    if isinstance(raw, bool):
        return None, [FLAG_INVALID]
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None, [FLAG_INVALID]
    if not math.isfinite(value):
        return None, [FLAG_INVALID]

    flags: list[str] = []
    clamped = min(max(value, P_OUTPERFORM_MIN), P_OUTPERFORM_MAX)
    if clamped != value:
        flags.append(FLAG_CLAMPED)
    if not p_consistent_with_rating(clamped, rating):
        flags.append(FLAG_INCONSISTENT)
    return clamped, flags


def p_consistent_with_rating(p: float, rating: str) -> bool:
    """True when ``p`` does not contradict the rating's direction."""
    action = rating_to_action(rating)
    if action == "buy":
        return p >= 0.5
    if action == "sell":
        return p <= 0.5
    return abs(p - 0.5) <= HOLD_P_TOLERANCE


def stub_p_outperform(rating: str) -> float:
    """Deterministic, rating-consistent placeholder for stub runs (always flagged stub)."""
    return _STUB_P_BY_RATING.get(str(rating).strip().lower(), 0.5)
