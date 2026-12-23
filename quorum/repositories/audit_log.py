from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AuditLog


class AuditLogRepository:
    async def append(self, session: AsyncSession, entry: AuditLog) -> AuditLog:
        session.add(entry)
        await session.flush()
        return entry

    async def list_by_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        action: str | None = None,
    ) -> list[AuditLog]:
        query = select(AuditLog).where(AuditLog.org_id == org_id)
        if action:
            query = query.where(AuditLog.action == action)
        result = await session.execute(
            query.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def list_for_resource(
        self,
        session: AsyncSession,
        resource_id: UUID,
        *,
        org_id: UUID,
        action: str | None = None,
    ) -> list[AuditLog]:
        """Entries about one resource, oldest first."""
        query = select(AuditLog).where(
            AuditLog.resource_id == resource_id, AuditLog.org_id == org_id
        )
        if action:
            query = query.where(AuditLog.action == action)
        result = await session.execute(query.order_by(AuditLog.created_at, AuditLog.id))
        return list(result.scalars().all())
