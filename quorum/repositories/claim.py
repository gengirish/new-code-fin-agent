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
            select(Claim)
            .where(Claim.analysis_run_id == run_id)
            .order_by(Claim.agent, Claim.text)
        )
        return list(result.scalars().all())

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
