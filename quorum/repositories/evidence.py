from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.evidence_time import evidence_published_at, is_known_as_of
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
        as_of: datetime | None = None,
        limit: int = 500,
    ) -> list[Evidence]:
        """Newest evidence for a ticker, restricted to what was known at ``as_of``.

        ``as_of`` None (a live run) applies no point-in-time filter. Otherwise a
        dated row must be published at or before ``as_of``; an undated row is
        judged by :func:`is_known_as_of` (undated news/social withheld, anything
        else known by its fetch time). Rows ingested before ``published_at`` was
        populated fall back to the time recorded in their metadata.
        """
        symbol = ticker_symbol.upper()
        stmt = (
            select(Evidence)
            .join(IngestionRun, Evidence.run_id == IngestionRun.id)
            .where(Evidence.org_id == org_id, IngestionRun.ticker_symbol == symbol)
        )
        if as_of is not None:
            stmt = stmt.where(
                or_(
                    Evidence.published_at <= as_of,
                    Evidence.published_at.is_(None),
                )
            )
        result = await session.execute(stmt.order_by(Evidence.retrieved_at.desc()).limit(limit))
        rows = list(result.scalars().all())
        if as_of is None:
            return rows
        return [
            row
            for row in rows
            if is_known_as_of(
                source_type=row.source_type,
                published_at=row.published_at
                or evidence_published_at(row.source_type, row.metadata_),
                retrieved_at=row.retrieved_at,
                as_of=as_of,
            )
        ]
