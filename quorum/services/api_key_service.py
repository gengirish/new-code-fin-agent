"""API key lifecycle — issuance, listing, revocation, and verification."""

from __future__ import annotations

import hashlib
import secrets
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import NotFoundError
from quorum.domain.models import ApiKey
from quorum.repositories.api_key import ApiKeyRepository
from quorum.services.audit_service import AuditService

_RAW_KEY_PREFIX = "quorum_"
# Leading characters of the raw key stored in clear so admins can tell keys apart.
_DISPLAY_PREFIX_LENGTH = 12


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


class ApiKeyService:
    def __init__(
        self,
        *,
        api_key_repo: ApiKeyRepository | None = None,
        audit: AuditService | None = None,
    ) -> None:
        self._api_key_repo = api_key_repo or ApiKeyRepository()
        self._audit = audit or AuditService()

    async def create_key(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        actor_user_id: UUID,
        name: str,
        scopes: list[str],
    ) -> tuple[ApiKey, str]:
        """Issue a key and return it with the raw secret, which is never stored."""
        raw_key = f"{_RAW_KEY_PREFIX}{secrets.token_urlsafe(32)}"
        api_key = await self._api_key_repo.create(
            session,
            org_id=org_id,
            name=name,
            key_hash=hash_api_key(raw_key),
            key_prefix=raw_key[:_DISPLAY_PREFIX_LENGTH],
            scopes=scopes,
            created_by=actor_user_id,
        )
        await self._audit.record(
            session,
            org_id,
            AuditAction.API_KEY_CREATED,
            AuditResourceType.API_KEY,
            actor_user_id=actor_user_id,
            resource_id=api_key.id,
            metadata={"name": name, "scopes": scopes, "key_prefix": api_key.key_prefix},
        )
        return api_key, raw_key

    async def list_keys(self, session: AsyncSession, org_id: UUID) -> list[ApiKey]:
        return await self._api_key_repo.list_by_org(session, org_id)

    async def revoke_key(
        self,
        session: AsyncSession,
        *,
        key_id: UUID,
        org_id: UUID,
        actor_user_id: UUID,
    ) -> ApiKey:
        revoked = await self._api_key_repo.revoke(session, key_id=key_id, org_id=org_id)
        if revoked is None:
            raise NotFoundError("API key not found")
        await self._audit.record(
            session,
            org_id,
            AuditAction.API_KEY_REVOKED,
            AuditResourceType.API_KEY,
            actor_user_id=actor_user_id,
            resource_id=key_id,
            metadata={"name": revoked.name, "key_prefix": revoked.key_prefix},
        )
        return revoked

    async def verify(self, session: AsyncSession, raw_key: str) -> ApiKey | None:
        """Return the active key matching ``raw_key``, or None if unknown/expired."""
        return await self._api_key_repo.get_active_by_hash(session, hash_api_key(raw_key))
