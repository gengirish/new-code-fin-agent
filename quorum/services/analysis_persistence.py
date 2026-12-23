"""Persist agent graph node updates to claims, steps, and debate transcripts."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.state import ClaimOutput, DebateRound
from quorum.domain.claim_identity import claim_key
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

logger = logging.getLogger(__name__)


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
    ) -> datetime | None:
        """Persist one node update; return the step's ``completed_at`` (UTC)."""
        step = await self._step_repo.append_step(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            agent_name=node_name,
            step_order=step_order,
            output=serialize_update(update),
        )

        debate_rounds = parse_debate_rounds(update.get("debate_transcripts"))
        for debate_round in debate_rounds:
            await self._persist_debate_round(session, org_id, run_id, node_name, debate_round)

        # Debate and risk nodes return the same claims top-level and inside their
        # DebateRound (QA D3). Persist each claim once, and skip keys already stored
        # for the run so a replayed node update writes nothing new.
        candidates = parse_claims(update.get("claims")) + [
            claim for debate_round in debate_rounds for claim in debate_round.claims
        ]
        if candidates:
            stored = await self._claim_repo.existing_keys(session, run_id, org_id=org_id)
            for claim_output in candidates:
                key = claim_key(claim_output.agent, claim_output.text, claim_output.stance)
                if key in stored:
                    continue
                stored.add(key)
                await self._persist_claim(session, org_id, run_id, claim_output)
        return getattr(step, "completed_at", None)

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
            evidence_fallback=claim_output.evidence_fallback,
        )
        created = await self._claim_repo.create_batch(session, [row])
        evidence_ids = list(
            dict.fromkeys(
                parsed
                for eid in claim_output.evidence_ids
                if (parsed := parse_uuid(eid)) is not None
            )
        )
        dropped = len(claim_output.evidence_ids) - len(
            [eid for eid in claim_output.evidence_ids if parse_uuid(eid) is not None]
        )
        if dropped or not evidence_ids:
            # QA D2: ids that are not evidence UUIDs used to vanish here silently,
            # leaving claims with 0 refs. Make every loss visible in the logs.
            logger.warning(
                "claim persisted with dropped evidence refs run=%s agent=%s "
                "dropped_ids=%d linked=%d",
                run_id,
                claim_output.agent,
                dropped,
                len(evidence_ids),
            )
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
