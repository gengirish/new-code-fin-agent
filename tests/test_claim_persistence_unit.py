"""QA D2/D3: claim persistence writes each claim once and never drops refs silently."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from quorum.agents.state import ClaimOutput, DebateRound
from quorum.domain.claim_identity import claim_key, unique_by_claim_key
from quorum.services.analysis_hitl import summarize_interrupt_state
from quorum.services.analysis_persistence import AnalysisPersistence


class _FakeClaimRepo:
    """Remembers rows like the DB would, including keys stored by earlier updates."""

    def __init__(self) -> None:
        self.created: list[Any] = []
        self.links: dict[UUID, list[UUID]] = {}

    async def create_batch(self, _session: Any, rows: list[Any]) -> list[Any]:
        for row in rows:
            row.id = uuid4()
        self.created.extend(rows)
        return rows

    async def link_evidence(self, _session: Any, claim_id: UUID, ids: list[UUID]) -> None:
        self.links[claim_id] = list(ids)

    async def existing_keys(self, _session: Any, _run_id: UUID, *, org_id: UUID) -> set[Any]:
        return {claim_key(r.agent, r.text, r.stance) for r in self.created}


def _persistence(repo: _FakeClaimRepo) -> AnalysisPersistence:
    return AnalysisPersistence(
        claim_repo=repo,  # type: ignore[arg-type]
        step_repo=SimpleNamespace(append_step=AsyncMock()),  # type: ignore[arg-type]
        debate_repo=SimpleNamespace(append_transcript=AsyncMock()),  # type: ignore[arg-type]
    )


def _claim(text: str, *, agent: str = "bear_researcher", ids: list[str] | None = None):
    return ClaimOutput(
        text=text,
        stance="bearish",
        confidence=0.6,
        evidence_ids=ids if ids is not None else [str(uuid4())],
        agent=agent,
    )


async def _persist(persistence: AnalysisPersistence, run_id: UUID, update: dict) -> None:
    await persistence.persist_node_update(
        AsyncMock(),
        org_id=uuid4(),
        run_id=run_id,
        node_name="bear_researcher",
        step_order=7,
        update=update,
    )


def _debate_update(claims: list[ClaimOutput]) -> dict:
    return {
        "claims": claims,
        "debate_transcripts": [
            DebateRound(round_number=1, agent="bear_researcher", summary="s", claims=claims)
        ],
    }


def test_claim_key_ignores_case_and_whitespace() -> None:
    assert claim_key("Bull_Researcher", "  Margin   expands ", "Bullish") == claim_key(
        "bull_researcher", "margin expands", "bullish"
    )
    assert claim_key("bull_researcher", "x", "bullish") != claim_key(
        "bear_researcher", "x", "bullish"
    )


def test_unique_by_claim_key_keeps_first() -> None:
    a, b, c = _claim("one"), _claim("ONE "), _claim("two")
    kept = unique_by_claim_key([a, b, c], lambda x: claim_key(x.agent, x.text, x.stance))
    assert kept == [a, c]


@pytest.mark.asyncio
async def test_replayed_update_writes_nothing_new() -> None:
    repo = _FakeClaimRepo()
    persistence = _persistence(repo)
    run_id = uuid4()
    update = _debate_update([_claim("Valuation stretched"), _claim("Margins peaking")])

    await _persist(persistence, run_id, update)
    await _persist(persistence, run_id, update)  # e.g. a worker retry replays the node

    assert len(repo.created) == 2


@pytest.mark.asyncio
async def test_claims_only_in_a_debate_round_are_still_saved() -> None:
    repo = _FakeClaimRepo()
    claims = [_claim("Round-only claim")]
    update = {
        "debate_transcripts": [
            DebateRound(round_number=2, agent="bear_researcher", summary="s", claims=claims)
        ]
    }
    await _persist(_persistence(repo), uuid4(), update)
    assert [r.text for r in repo.created] == ["Round-only claim"]


@pytest.mark.asyncio
async def test_non_uuid_refs_are_logged_not_silently_dropped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The D2 mechanism: ids a model invents are not evidence UUIDs and cannot link."""
    repo = _FakeClaimRepo()
    real = str(uuid4())
    update = {
        "claims": [
            _claim("Invented only", ids=["ev-1", "10-K p.3"]),
            _claim("One real, one invented", ids=[real, "ev-2", real]),
        ]
    }
    with caplog.at_level(logging.WARNING, logger="quorum.services.analysis_persistence"):
        await _persist(_persistence(repo), uuid4(), update)

    invented, mixed = repo.created
    assert invented.id not in repo.links  # 0 refs: what the 09/12 runs showed
    assert repo.links[mixed.id] == [UUID(real)]  # deduped, linked once
    messages = [r.getMessage() for r in caplog.records]
    assert any("dropped_ids=2 linked=0" in m for m in messages)
    assert any("dropped_ids=1 linked=1" in m for m in messages)


def test_interrupt_claim_count_matches_unique_claims() -> None:
    claim = _claim("Valuation stretched")
    summary = summarize_interrupt_state(
        run_id="r",
        run_status="awaiting_review",
        pending_nodes=["portfolio_manager"],
        state_values={"claims": [claim, claim.model_copy(), _claim("Other")]},
    )
    assert summary.claim_count == 2
