"""QA D4: thesis text is shortened on word boundaries only, never mid-word."""

from __future__ import annotations

import pytest
from quorum.domain.thesis_text import (
    ELLIPSIS,
    compose_debate_thesis,
    shorten,
    split_debate_thesis,
)
from quorum.services.analysis_hitl import (
    EXECUTIVE_SUMMARY_CHARS,
    HumanResumeInput,
    build_human_final_decision,
)

# The TATASTEEL journal showed exactly this shape before the fix.
_BULL = " ".join(["creates a favorable risk reward"] * 30)
_BEAR = " ".join(["valuation unjustified by disclosed margins"] * 30)


@pytest.mark.parametrize(
    ("text", "limit", "expected"),
    [
        ("short thesis", 50, "short thesis"),
        ("exactly ten", 11, "exactly ten"),
        ("alpha beta gamma delta", 12, f"alpha beta{ELLIPSIS}"),
        ("alpha, beta gamma", 9, f"alpha{ELLIPSIS}"),  # trailing punctuation dropped
        ("supercalifragilistic", 8, f"superca{ELLIPSIS}"),  # one token longer than limit
        ("  padded  ", 20, "padded"),
        ("", 10, ""),
    ],
)
def test_shorten(text: str, limit: int, expected: str) -> None:
    assert shorten(text, limit) == expected
    assert len(shorten(text, limit)) <= max(limit, len(text.strip()))


def test_shorten_never_cuts_mid_word() -> None:
    full = compose_debate_thesis(_BULL, _BEAR)
    for limit in range(20, 600, 7):
        shown = shorten(full, limit)
        body = shown.removesuffix(ELLIPSIS).rstrip()
        assert full.startswith(body)
        assert full[len(body)] in " ,;:—-\n", f"cut mid-word at limit {limit}: {body[-20:]!r}"


def test_compose_and_split_round_trip() -> None:
    composed = compose_debate_thesis(_BULL, _BEAR)
    assert split_debate_thesis(composed) == (_BULL, _BEAR)


def test_split_ignores_plain_theses() -> None:
    assert split_debate_thesis("Buy on margin recovery.") is None
    assert split_debate_thesis(None) is None


def test_hitl_approval_keeps_full_debate_and_a_clean_summary() -> None:
    decision = build_human_final_decision(
        HumanResumeInput(action="hold", conviction=0.68),
        {"bull_thesis": _BULL, "bear_thesis": _BEAR},
    )
    assert split_debate_thesis(decision.investment_thesis) == (_BULL, _BEAR)
    assert decision.executive_summary.endswith(ELLIPSIS)
    assert len(decision.executive_summary) <= EXECUTIVE_SUMMARY_CHARS
    assert "favorabl " not in decision.executive_summary


def test_hitl_override_text_is_kept_whole() -> None:
    override = "Analyst thesis. " * 10
    decision = build_human_final_decision(
        HumanResumeInput(action="hold", conviction=0.5, thesis_override=override),
        {"bull_thesis": _BULL, "bear_thesis": _BEAR},
    )
    assert decision.investment_thesis == override
    assert decision.executive_summary == override.strip()
