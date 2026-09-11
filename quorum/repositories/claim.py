from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Claim, ClaimEvidence


class ClaimRepository:
    async def create_batch(self, session: AsyncSession, rows: list[Claim]) -> list[Claim]:
        if not rows:
            return []
        session.add_all(rows)
        await session.flush()
        return rows

    async def list_by_run(self, session: AsyncSession, run_id: UUID) -> list[Claim]:
        result = await session.execute(
            select(Claim).where(Claim.analysis_run_id == run_id).order_by(Claim.agent, Claim.text)
        )
        return list(result.scalars().all())

    async def evidence_ids_by_claim(
        self,
        session: AsyncSession,
        claim_ids: list[UUID],
    ) -> dict[UUID, list[UUID]]:
        """Map each claim id to its linked evidence ids (empty list when unlinked)."""
        if not claim_ids:
            return {}
        result = await session.execute(
            select(ClaimEvidence.claim_id, ClaimEvidence.evidence_id).where(
                ClaimEvidence.claim_id.in_(claim_ids)
            )
        )
        mapping: dict[UUID, list[UUID]] = {claim_id: [] for claim_id in claim_ids}
        for claim_id, evidence_id in result.all():
            mapping[claim_id].append(evidence_id)
        return mapping

    async def link_evidence(
        self,
        session: AsyncSession,
        claim_id: UUID,
        evidence_ids: list[UUID],
    ) -> None:
        if not evidence_ids:
            return
        session.add_all(
            ClaimEvidence(claim_id=claim_id, evidence_id=evidence_id)
            for evidence_id in evidence_ids
        )
        await session.flush()
