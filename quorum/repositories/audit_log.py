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
    ) -> list[AuditLog]:
        result = await session.execute(
            select(AuditLog)
            .where(AuditLog.org_id == org_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())
