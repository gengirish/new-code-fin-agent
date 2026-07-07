from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Evidence, IngestionRun


class EvidenceRepository:
    async def create_batch(self, session: AsyncSession, rows: list[Evidence]) -> list[Evidence]:
        if not rows:
            return []
        session.add_all(rows)
        await session.flush()
        return rows

    async def list_by_run(self, session: AsyncSession, run_id: UUID) -> list[Evidence]:
        result = await session.execute(
            select(Evidence).where(Evidence.run_id == run_id).order_by(Evidence.retrieved_at.desc())
        )
        return list(result.scalars().all())

    async def get_by_id(self, session: AsyncSession, evidence_id: UUID) -> Evidence | None:
        result = await session.execute(select(Evidence).where(Evidence.id == evidence_id))
        return result.scalar_one_or_none()

    async def get_by_ids(
        self,
        session: AsyncSession,
        org_id: UUID,
        evidence_ids: list[UUID],
    ) -> list[Evidence]:
        if not evidence_ids:
            return []
        result = await session.execute(
            select(Evidence)
            .where(Evidence.org_id == org_id, Evidence.id.in_(evidence_ids))
            .order_by(Evidence.retrieved_at.desc())
        )
        return list(result.scalars().all())

    async def search_by_source_ref(
        self,
        session: AsyncSession,
        org_id: UUID,
        source_ref: str,
        *,
        limit: int = 50,
    ) -> list[Evidence]:
        result = await session.execute(
            select(Evidence)
            .where(Evidence.org_id == org_id, Evidence.source_ref == source_ref)
            .order_by(Evidence.retrieved_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def list_for_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        *,
        limit: int = 500,
    ) -> list[Evidence]:
        symbol = ticker_symbol.upper()
        result = await session.execute(
            select(Evidence)
            .join(IngestionRun, Evidence.run_id == IngestionRun.id)
            .where(Evidence.org_id == org_id, IngestionRun.ticker_symbol == symbol)
            .order_by(Evidence.retrieved_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
