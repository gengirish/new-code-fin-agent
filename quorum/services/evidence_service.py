from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Evidence
from quorum.repositories.evidence import EvidenceRepository


class EvidenceService:
    def __init__(self, evidence_repo: EvidenceRepository | None = None) -> None:
        self._evidence_repo = evidence_repo or EvidenceRepository()

    async def list_by_run(self, session: AsyncSession, run_id: UUID) -> list[Evidence]:
        return await self._evidence_repo.list_by_run(session, run_id)

    async def get_by_id(self, session: AsyncSession, evidence_id: UUID) -> Evidence | None:
        return await self._evidence_repo.get_by_id(session, evidence_id)

    async def search_by_source_ref(
        self,
        session: AsyncSession,
        org_id: UUID,
        source_ref: str,
        *,
        limit: int = 50,
    ) -> list[Evidence]:
        return await self._evidence_repo.search_by_source_ref(
            session, org_id, source_ref, limit=limit
        )
