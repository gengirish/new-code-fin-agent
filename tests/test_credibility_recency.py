"""Recency is measured against the run's as-of (trade) date, not wall-clock now."""

from __future__ import annotations

from datetime import UTC, datetime

from quorum.agents.nodes.trust import credibility_scorer_node
from quorum.agents.state import EvidenceItem
from quorum.domain.credibility import resolve_as_of, score_evidence_items


def _ev(eid: str, date: str) -> dict:
    return EvidenceItem(
        id=eid,
        source_type="news",
        source_ref=f"https://reuters.com/{eid}",
        content=f"Article {eid}",
        metadata={"published_at": date},
    ).model_dump()


def _recency(rows: list[dict], eid: str) -> float:
    return next(r["recency"] for r in rows if r["evidence_id"] == eid)


def test_recency_relative_to_as_of_not_now():
    evidence = [_ev("a", "2020-03-01")]
    backtest, _ = score_evidence_items(evidence, as_of="2020-03-02")
    live, _ = score_evidence_items(evidence)
    assert _recency(backtest, "a") == 0.98
    assert _recency(live, "a") == 0.25


def test_items_after_as_of_get_lowest_recency():
    evidence = [_ev("past", "2015-01-01"), _ev("future", "2020-06-01")]
    rows, _ = score_evidence_items(evidence, as_of="2020-03-02")
    assert _recency(rows, "future") == 0.0
    assert _recency(rows, "future") < _recency(rows, "past")


def test_same_day_evidence_is_not_future():
    rows, _ = score_evidence_items([_ev("today", "2020-03-02T15:30:00Z")], as_of="2020-03-02")
    assert _recency(rows, "today") == 0.98


def test_resolve_as_of_defaults_and_end_of_day():
    assert resolve_as_of("2020-03-02") == datetime(2020, 3, 2, 23, 59, 59, 999999, tzinfo=UTC)
    before = datetime.now(UTC)
    assert resolve_as_of(None) >= before
    assert resolve_as_of("not-a-date") >= before


def test_datetime_as_of_accepted():
    rows, _ = score_evidence_items([_ev("a", "2020-02-20")], as_of=datetime(2020, 3, 1, tzinfo=UTC))
    assert _recency(rows, "a") == 0.78


def test_credibility_scorer_node_uses_trade_date():
    state = {"trade_date": "2020-03-02", "evidence": [_ev("a", "2020-03-01")]}
    out = credibility_scorer_node(state)
    assert _recency(out["source_credibility"], "a") == 0.98
