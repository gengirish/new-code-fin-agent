from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import UsageRecord


class UsageRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        metric: str,
        quantity: int = 1,
    ) -> UsageRecord:
        row = UsageRecord(org_id=org_id, metric=metric, quantity=quantity)
        session.add(row)
        await session.flush()
        return row

    async def list_by_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        metric: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UsageRecord]:
        query = select(UsageRecord).where(UsageRecord.org_id == org_id)
        if metric is not None:
            query = query.where(UsageRecord.metric == metric)
        query = query.order_by(UsageRecord.recorded_at.desc()).limit(limit).offset(offset)
        result = await session.execute(query)
        return list(result.scalars().all())

    async def sum_by_metric(
        self,
        session: AsyncSession,
        org_id: UUID,
        metric: str,
    ) -> int:
        result = await session.execute(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.org_id == org_id,
                UsageRecord.metric == metric,
            )
        )
        return int(result.scalar_one())
