from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import ApiKey


class ApiKeyRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        name: str,
        key_hash: str,
        key_prefix: str,
        scopes: list[str],
        created_by: UUID | None = None,
        expires_at: datetime | None = None,
    ) -> ApiKey:
        api_key = ApiKey(
            org_id=org_id,
            name=name,
            key_hash=key_hash,
            key_prefix=key_prefix,
            scopes=scopes,
            created_by=created_by,
            expires_at=expires_at,
        )
        session.add(api_key)
        await session.flush()
        return api_key

    async def get_active_by_hash(self, session: AsyncSession, key_hash: str) -> ApiKey | None:
        now = datetime.now(UTC)
        result = await session.execute(
            select(ApiKey).where(
                ApiKey.key_hash == key_hash,
                or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > now),
            )
        )
        return result.scalar_one_or_none()

    async def list_by_prefix(self, session: AsyncSession, key_prefix: str) -> list[ApiKey]:
        """Keys sharing ``key_prefix`` that the session may see (see ``set_api_key_lookup``)."""
        result = await session.execute(select(ApiKey).where(ApiKey.key_prefix == key_prefix))
        return list(result.scalars().all())

    async def touch_last_used(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        key_id: UUID,
        at: datetime,
    ) -> None:
        await session.execute(
            update(ApiKey)
            .where(ApiKey.id == key_id, ApiKey.org_id == org_id)
            .values(last_used_at=at)
        )

    async def list_by_org(self, session: AsyncSession, org_id: UUID) -> list[ApiKey]:
        result = await session.execute(
            select(ApiKey).where(ApiKey.org_id == org_id).order_by(ApiKey.created_at.desc())
        )
        return list(result.scalars().all())

    async def revoke(
        self,
        session: AsyncSession,
        *,
        key_id: UUID,
        org_id: UUID,
    ) -> ApiKey | None:
        now = datetime.now(UTC)
        result = await session.execute(
            update(ApiKey)
            .where(
                ApiKey.id == key_id,
                ApiKey.org_id == org_id,
                or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > now),
            )
            .values(expires_at=now)
            .returning(ApiKey)
        )
        return result.scalar_one_or_none()
