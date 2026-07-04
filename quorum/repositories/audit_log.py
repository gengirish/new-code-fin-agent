from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AuditLog


class AuditLogRepository:
    async def append(self, session: AsyncSession, entry: AuditLog) -> AuditLog:
        session.add(entry)
        await session.flush()
        return entry
