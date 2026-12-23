from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AlertEvent


class AlertRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        watchlist_item_id: UUID,
        analysis_run_id: UUID,
        alert_type: str,
        message: str,
    ) -> AlertEvent:
        row = AlertEvent(
            org_id=org_id,
            watchlist_item_id=watchlist_item_id,
            analysis_run_id=analysis_run_id,
            alert_type=alert_type,
            message=message,
        )
        session.add(row)
        await session.flush()
        return row

    async def get_by_id(
        self, session: AsyncSession, alert_id: UUID, *, org_id: UUID
    ) -> AlertEvent | None:
        result = await session.execute(
            select(AlertEvent).where(AlertEvent.id == alert_id, AlertEvent.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        unacknowledged_only: bool = False,
        limit: int = 50,
    ) -> list[AlertEvent]:
        query = select(AlertEvent).where(AlertEvent.org_id == org_id)
        if unacknowledged_only:
            query = query.where(AlertEvent.acknowledged_at.is_(None))
        result = await session.execute(query.order_by(AlertEvent.created_at.desc()).limit(limit))
        return list(result.scalars().all())

    async def acknowledge(
        self, session: AsyncSession, alert_id: UUID, *, org_id: UUID
    ) -> AlertEvent | None:
        row = await self.get_by_id(session, alert_id, org_id=org_id)
        if row is None:
            return None
        row.acknowledged_at = datetime.now(UTC)
        await session.flush()
        return row
