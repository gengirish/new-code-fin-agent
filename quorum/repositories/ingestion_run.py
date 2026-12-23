from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import IngestionRun


class IngestionRunRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        ticker_symbol: str,
        sources: list[str],
        run_id: UUID | None = None,
    ) -> IngestionRun:
        run = IngestionRun(
            id=run_id,
            org_id=org_id,
            ticker_symbol=ticker_symbol.upper(),
            status="running",
            sources=sources,
        )
        session.add(run)
        await session.flush()
        return run

    async def update_status(
        self,
        session: AsyncSession,
        run_id: UUID,
        *,
        org_id: UUID,
        status: str,
        error_message: str | None = None,
        stats: dict | None = None,
    ) -> IngestionRun | None:
        run = await self.get_by_id(session, run_id, org_id=org_id)
        if run is None:
            return None
        run.status = status
        if error_message is not None:
            run.error_message = error_message
        if stats is not None:
            run.stats = stats
        if status in ("completed", "failed", "partial"):
            run.completed_at = datetime.now(UTC)
        await session.flush()
        return run

    async def get_by_id(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> IngestionRun | None:
        result = await session.execute(
            select(IngestionRun).where(IngestionRun.id == run_id, IngestionRun.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[IngestionRun]:
        result = await session.execute(
            select(IngestionRun)
            .where(IngestionRun.org_id == org_id)
            .order_by(IngestionRun.started_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())
