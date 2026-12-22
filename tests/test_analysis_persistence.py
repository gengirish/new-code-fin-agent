"""Node-update persistence: each claim is stored once."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from quorum.agents.state import ClaimOutput, DebateRound
from quorum.services.analysis_persistence import AnalysisPersistence

pytestmark = pytest.mark.unit


def _claim(text: str) -> ClaimOutput:
    return ClaimOutput(
        text=text,
        stance="bearish",
        confidence=0.8,
        evidence_ids=[str(uuid4())],
        agent="bear_researcher",
    )


@pytest.mark.asyncio
async def test_debate_claims_returned_twice_are_persisted_once() -> None:
    claim_repo = MagicMock()
    claim_repo.create_batch = AsyncMock(return_value=[MagicMock(id=uuid4())])
    claim_repo.link_evidence = AsyncMock()
    claim_repo.existing_keys = AsyncMock(return_value=set())
    debate_repo = MagicMock(append_transcript=AsyncMock())
    persistence = AnalysisPersistence(
        claim_repo=claim_repo,
        step_repo=MagicMock(append_step=AsyncMock()),
        debate_repo=debate_repo,
    )
    claims = [_claim("App Store growth slowed."), _claim("Tariffs threaten guidance.")]
    update = {
        "claims": claims,  # debate nodes return the same claims here...
        "debate_transcripts": [  # ...and inside their debate round
            DebateRound(round_number=1, agent="bear_researcher", summary="Bear.", claims=claims)
        ],
    }

    await persistence.persist_node_update(
        MagicMock(),
        org_id=uuid4(),
        run_id=uuid4(),
        node_name="bear_researcher",
        step_order=6,
        update=update,
    )

    assert claim_repo.create_batch.await_count == 2
    assert claim_repo.link_evidence.await_count == 2
    debate_repo.append_transcript.assert_awaited_once()


@pytest.mark.asyncio
async def test_round_only_claims_are_still_persisted() -> None:
    claim_repo = MagicMock()
    claim_repo.create_batch = AsyncMock(return_value=[MagicMock(id=uuid4())])
    claim_repo.link_evidence = AsyncMock()
    claim_repo.existing_keys = AsyncMock(return_value=set())
    persistence = AnalysisPersistence(
        claim_repo=claim_repo,
        step_repo=MagicMock(append_step=AsyncMock()),
        debate_repo=MagicMock(append_transcript=AsyncMock()),
    )
    update = {
        "debate_transcripts": [
            DebateRound(
                round_number=1,
                agent="bear_researcher",
                summary="Bear.",
                claims=[_claim("Only here.")],
            )
        ],
    }
    await persistence.persist_node_update(
        MagicMock(),
        org_id=uuid4(),
        run_id=uuid4(),
        node_name="bear_researcher",
        step_order=6,
        update=update,
    )
    assert claim_repo.create_batch.await_count == 1
