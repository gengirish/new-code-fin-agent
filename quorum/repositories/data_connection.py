from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import OrgDataConnection


class DataConnectionRepository:
    async def get(
        self, session: AsyncSession, *, org_id: UUID, vendor: str
    ) -> OrgDataConnection | None:
        result = await session.execute(
            select(OrgDataConnection).where(
                OrgDataConnection.org_id == org_id, OrgDataConnection.vendor == vendor
            )
        )
        return result.scalar_one_or_none()

    async def list_by_org(self, session: AsyncSession, org_id: UUID) -> list[OrgDataConnection]:
        result = await session.execute(
            select(OrgDataConnection)
            .where(OrgDataConnection.org_id == org_id)
            .order_by(OrgDataConnection.vendor)
        )
        return list(result.scalars().all())

    async def upsert(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        vendor: str,
        encrypted_credential: bytes,
        key_version: int,
        config: dict,
        created_by: UUID | None,
    ) -> OrgDataConnection:
        row = await self.get(session, org_id=org_id, vendor=vendor)
        if row is None:
            row = OrgDataConnection(org_id=org_id, vendor=vendor, created_by=created_by)
            session.add(row)
        row.encrypted_credential = encrypted_credential
        row.key_version = key_version
        row.config = config
        row.status = "connected"
        row.last_error = None
        row.updated_at = datetime.now(UTC)
        await session.flush()
        await session.refresh(row)  # load server defaults (created_at) for the caller
        return row

    async def delete(self, session: AsyncSession, *, org_id: UUID, vendor: str) -> bool:
        result = await session.execute(
            delete(OrgDataConnection)
            .where(OrgDataConnection.org_id == org_id, OrgDataConnection.vendor == vendor)
            .returning(OrgDataConnection.id)
        )
        return result.first() is not None

    def record_success(self, row: OrgDataConnection) -> None:
        now = datetime.now(UTC)
        row.status = "connected"
        row.last_success_at = now
        row.last_error = None
        row.updated_at = now

    def record_error(self, row: OrgDataConnection, *, error: str, status: str) -> None:
        row.status = status
        row.last_error = error[:255]
        row.updated_at = datetime.now(UTC)

    def replace_blob(
        self, row: OrgDataConnection, *, encrypted_credential: bytes, key_version: int
    ) -> None:
        row.encrypted_credential = encrypted_credential
        row.key_version = key_version
        row.updated_at = datetime.now(UTC)
