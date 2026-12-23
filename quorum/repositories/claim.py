from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.claim_identity import ClaimKey, claim_key, unique_by_claim_key
from quorum.domain.models import Claim, ClaimEvidence


class ClaimRepository:
    async def create_batch(self, session: AsyncSession, rows: list[Claim]) -> list[Claim]:
        if not rows:
            return []
        session.add_all(rows)
        await session.flush()
        return rows

    async def list_by_run(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> list[Claim]:
        """Unique claims for a run; duplicate rows from before the D3 fix collapse to one."""
        result = await session.execute(
            select(Claim)
            .where(Claim.analysis_run_id == run_id, Claim.org_id == org_id)
            .order_by(Claim.agent, Claim.text, Claim.id)
        )
        return unique_by_claim_key(result.scalars().all(), _key_of)

    async def existing_keys(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> set[ClaimKey]:
        """Claim keys already stored for a run, so a replayed node update is a no-op."""
        result = await session.execute(
            select(Claim.agent, Claim.text, Claim.stance).where(
                Claim.analysis_run_id == run_id, Claim.org_id == org_id
            )
        )
        return {claim_key(agent, text, stance) for agent, text, stance in result.all()}

    async def evidence_ids_by_claim(
        self,
        session: AsyncSession,
        claim_ids: list[UUID],
        *,
        org_id: UUID,
    ) -> dict[UUID, list[UUID]]:
        """Map each claim id to its linked evidence ids (empty list when unlinked).

        ``claim_evidence`` has no ``org_id`` of its own; the claim it hangs off does.
        """
        if not claim_ids:
            return {}
        result = await session.execute(
            select(ClaimEvidence.claim_id, ClaimEvidence.evidence_id)
            .join(Claim, Claim.id == ClaimEvidence.claim_id)
            .where(ClaimEvidence.claim_id.in_(claim_ids), Claim.org_id == org_id)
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


def _key_of(claim: Claim) -> ClaimKey:
    return claim_key(claim.agent, claim.text, claim.stance)
