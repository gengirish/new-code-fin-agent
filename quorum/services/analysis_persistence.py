"""Persist agent graph node updates to claims, steps, and debate transcripts."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.state import ClaimOutput, DebateRound
from quorum.domain.models import Claim
from quorum.repositories.agent_step import AgentStepRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.services.analysis_helpers import (
    debate_type_for_node,
    parse_claims,
    parse_debate_rounds,
    parse_uuid,
    serialize_update,
)


class AnalysisPersistence:
    """Write-through persistence for LangGraph node outputs."""

    def __init__(
        self,
        *,
        claim_repo: ClaimRepository | None = None,
        step_repo: AgentStepRepository | None = None,
        debate_repo: DebateRepository | None = None,
    ) -> None:
        self._claim_repo = claim_repo or ClaimRepository()
        self._step_repo = step_repo or AgentStepRepository()
        self._debate_repo = debate_repo or DebateRepository()

    async def persist_node_update(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        run_id: UUID,
        node_name: str,
        step_order: int,
        update: dict[str, Any],
    ) -> None:
        await self._step_repo.append_step(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            agent_name=node_name,
            step_order=step_order,
            output=serialize_update(update),
        )

        # Debate and risk nodes return each claim twice: in ``claims`` and inside their
        # debate round. Persist each claim once per update.
        persisted: set[tuple[Any, ...]] = set()

        async def persist_once(claim_output: ClaimOutput) -> None:
            key = _claim_key(claim_output)
            if key not in persisted:
                persisted.add(key)
                await self._persist_claim(session, org_id, run_id, claim_output)

        for claim_output in parse_claims(update.get("claims")):
            await persist_once(claim_output)

        for debate_round in parse_debate_rounds(update.get("debate_transcripts")):
            await self._persist_debate_round(session, org_id, run_id, node_name, debate_round)
            for claim_output in debate_round.claims:
                await persist_once(claim_output)

    async def _persist_claim(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        claim_output: ClaimOutput,
    ) -> None:
        row = Claim(
            org_id=org_id,
            analysis_run_id=run_id,
            agent=claim_output.agent,
            text=claim_output.text,
            stance=claim_output.stance,
            confidence=claim_output.confidence,
        )
        created = await self._claim_repo.create_batch(session, [row])
        evidence_ids = [
            parsed for eid in claim_output.evidence_ids if (parsed := parse_uuid(eid)) is not None
        ]
        if created and evidence_ids:
            await self._claim_repo.link_evidence(session, created[0].id, evidence_ids)

    async def _persist_debate_round(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        node_name: str,
        debate_round: DebateRound,
    ) -> None:
        debate_type = debate_type_for_node(node_name, debate_round.agent)
        await self._debate_repo.append_transcript(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            debate_type=debate_type,
            round=debate_round.round_number,
            speaker=debate_round.agent,
            content=debate_round.summary,
        )


def _claim_key(claim: ClaimOutput) -> tuple[Any, ...]:
    return (
        claim.agent,
        claim.stance,
        claim.text,
        claim.confidence,
        tuple(claim.evidence_ids),
    )
