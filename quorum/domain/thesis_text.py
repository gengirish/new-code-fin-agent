"""Thesis text helpers (QA D4): never cut text mid-word.

The HITL path used to slice bull and bear to 400 characters each and the joined
thesis to 500, so the journal showed "…a favorabl Bear case: …". These helpers
keep full text and shorten only on a word boundary, ending in an ellipsis.
"""

from __future__ import annotations

import re

ELLIPSIS = "…"
BULL_LABEL = "Bull case:"
BEAR_LABEL = "Bear case:"
_SPLIT = re.compile(
    rf"^\s*{re.escape(BULL_LABEL)}\s*(?P<bull>.*?)\s*{re.escape(BEAR_LABEL)}\s*(?P<bear>.*)$", re.S
)


def shorten(text: str, limit: int) -> str:
    """Return ``text`` unchanged if it fits, else a word-boundary prefix plus "…"."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - len(ELLIPSIS) + 1]
    boundary = cut.rfind(" ")
    if boundary <= 0:
        # One unbroken token longer than the limit: nothing sensible to keep.
        return text[: limit - len(ELLIPSIS)].rstrip() + ELLIPSIS
    return cut[:boundary].rstrip(" ,;:—-") + ELLIPSIS


def compose_debate_thesis(bull: str, bear: str) -> str:
    return f"{BULL_LABEL} {bull.strip()}\n\n{BEAR_LABEL} {bear.strip()}"


def split_debate_thesis(text: str | None) -> tuple[str, str] | None:
    """Split a composed "Bull case: … Bear case: …" thesis into its two parts."""
    match = _SPLIT.match(text or "")
    if match is None:
        return None
    return match.group("bull").strip(), match.group("bear").strip()
