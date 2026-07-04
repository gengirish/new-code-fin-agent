import hashlib
import secrets
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import ApiKey


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


class ApiKeyRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        name: str,
        scopes: list[str],
        created_by: UUID | None = None,
        expires_at: datetime | None = None,
    ) -> tuple[ApiKey, str]:
        raw_key = f"quorum_{secrets.token_urlsafe(32)}"
        api_key = ApiKey(
            org_id=org_id,
            name=name,
            key_hash=_hash_key(raw_key),
            key_prefix=raw_key[:12],
            scopes=scopes,
            created_by=created_by,
            expires_at=expires_at,
        )
        session.add(api_key)
        await session.flush()
        return api_key, raw_key

    async def verify(self, session: AsyncSession, raw_key: str) -> ApiKey | None:
        now = datetime.now(UTC)
        result = await session.execute(
            select(ApiKey).where(
                ApiKey.key_hash == _hash_key(raw_key),
                or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > now),
            )
        )
        api_key = result.scalar_one_or_none()
        return api_key

    async def list_by_org(self, session: AsyncSession, org_id: UUID) -> list[ApiKey]:
        result = await session.execute(
            select(ApiKey)
            .where(ApiKey.org_id == org_id)
            .order_by(ApiKey.created_at.desc())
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
