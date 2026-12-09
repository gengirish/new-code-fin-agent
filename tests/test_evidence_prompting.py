"""Evidence snippets expose citable ids; model-cited ids are filtered to the evidence set."""

from __future__ import annotations

import logging

from quorum.agents.schemas import ClaimDraft
from quorum.agents.state import (
    CITE_ONLY_LISTED_IDS,
    EvidenceItem,
    evidence_fallback_flags,
    evidence_snippet,
    sanitize_claim_evidence,
)


def _ev(eid: str, *, source: str = "news", date: str | None = None, content: str = "x") -> dict:
    meta = {"published_at": date} if date else {}
    return EvidenceItem(
        id=eid,
        source_type=source,
        source_ref=f"ref-{eid}",
        content=content,
        span="p1",
        metadata=meta,
    ).model_dump()


def _draft(*ids: str) -> ClaimDraft:
    return ClaimDraft(text="t", stance="neutral", confidence=0.5, evidence_ids=list(ids))


def test_snippet_includes_ids_and_instruction():
    state = {"evidence": [_ev("ev-1", content="Revenue grew 12%"), _ev("ev-2")]}
    text = evidence_snippet(state, ["ev-1", "ev-2"])
    assert text.startswith(CITE_ONLY_LISTED_IDS)
    assert "- [id=ev-1] (news · p1) Revenue grew 12%" in text
    assert "[id=ev-2]" in text


def test_snippet_empty_when_no_matching_evidence():
    assert evidence_snippet({"evidence": []}, ["missing"]) == "(no evidence spans available)"


def test_snippet_caps_items_and_char_budget():
    evidence = [_ev(f"ev-{i:02d}", content="word " * 200) for i in range(30)]
    state = {"evidence": evidence}
    ids = [e["id"] for e in evidence]
    text = evidence_snippet(state, ids)
    lines = [ln for ln in text.splitlines() if ln.startswith("- [id=")]
    assert 1 <= len(lines) <= 20
    assert all(len(ln) < 420 for ln in lines)
    assert len("\n".join(lines)) <= 6000
    assert "lower-ranked evidence items omitted" in text

    capped = evidence_snippet(state, ids[:5], limit=3)
    assert capped.count("[id=") == 3


def test_snippet_always_includes_first_item_even_over_budget():
    state = {"evidence": [_ev("big", content="y" * 1000)]}
    text = evidence_snippet(state, ["big"], max_chars=10)
    assert "[id=big]" in text


def test_snippet_orders_by_credibility_when_scored():
    state = {
        "evidence": [_ev("low"), _ev("high"), _ev("mid")],
        "credibility_scores": {"low": 0.2, "high": 0.9, "mid": 0.5},
    }
    text = evidence_snippet(state, ["low", "high", "mid"])
    assert text.index("[id=high]") < text.index("[id=mid]") < text.index("[id=low]")


def test_snippet_orders_by_recency_and_demotes_future_items():
    state = {
        "trade_date": "2025-06-30",
        "evidence": [
            _ev("undated"),
            _ev("old", date="2024-01-01"),
            _ev("future", date="2025-12-01"),
            _ev("fresh", date="2025-06-29"),
        ],
    }
    text = evidence_snippet(state, ["undated", "old", "future", "fresh"])
    order = [ln.split("]")[0] for ln in text.splitlines() if ln.startswith("- [id=")]
    assert order[:2] == ["- [id=fresh", "- [id=old"]
    # Undated and after-as-of items trail, keeping their original relative order.
    assert order[2:] == ["- [id=undated", "- [id=future"]


def test_snippet_stable_order_without_ranking_data():
    state = {"evidence": [_ev("c"), _ev("a"), _ev("b")]}
    text = evidence_snippet(state, ["c", "a", "b"])
    assert text.index("[id=c]") < text.index("[id=a]") < text.index("[id=b]")


def test_sanitize_drops_unknown_ids_and_keeps_valid(caplog):
    state = {"evidence": [_ev("ev-1"), _ev("ev-2")]}
    with caplog.at_level(logging.WARNING):
        out = sanitize_claim_evidence(
            state, [_draft("ev-2", "made-up", "ev-2")], ["ev-1"], agent="news_analyst"
        )
    assert out[0].evidence_ids == ["ev-2"]
    assert "dropped_ids=1" in caplog.text


def test_sanitize_falls_back_only_when_all_ids_invalid():
    state = {"evidence": [_ev("ev-1"), _ev("ev-2")]}
    out = sanitize_claim_evidence(
        state, [_draft("bogus-1", "bogus-2"), _draft("ev-2")], ["ev-1", "ev-2"], agent="bull"
    )
    assert out[0].evidence_ids == ["ev-1"]
    assert out[1].evidence_ids == ["ev-2"]


def test_sanitize_no_warning_when_clean(caplog):
    state = {"evidence": [_ev("ev-1")]}
    draft = _draft("ev-1")
    with caplog.at_level(logging.WARNING):
        out = sanitize_claim_evidence(state, [draft], ["ev-1"], agent="a")
    assert out[0] is draft
    assert "claim evidence sanitized" not in caplog.text


def test_fallback_flags_mark_only_sanitizer_supplied_refs():
    state = {"evidence": [_ev("ev-1"), _ev("ev-2")]}
    drafts = [_draft("bogus"), _draft("ev-2"), _draft("ev-1", "bogus")]
    clean = sanitize_claim_evidence(state, drafts, ["ev-1"], agent="bull")
    # Only the first claim cited nothing real; it got ev-1 as a placeholder.
    assert evidence_fallback_flags(state, drafts, clean) == [True, False, False]


def test_fallback_flags_false_when_sanitizer_is_bypassed():
    state = {"evidence": [_ev("ev-1")]}
    drafts = [_draft("bogus")]
    assert evidence_fallback_flags(state, drafts, drafts) == [False]
