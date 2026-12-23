"""API key lifecycle — issuance, listing, revocation, and verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.auth import AuthContext
from quorum.domain.enums import AuditAction, AuditResourceType, Role
from quorum.domain.errors import AuthenticationError, NotFoundError, ValidationFailedError
from quorum.domain.models import ApiKey
from quorum.domain.scopes import RUNS_WRITE, expand_scopes, unknown_scopes
from quorum.infra.db import set_api_key_lookup, set_org_context
from quorum.repositories.api_key import ApiKeyRepository
from quorum.repositories.usage import UsageRepository
from quorum.services.audit_service import AuditService

_RAW_KEY_PREFIX = "quorum_"
# Leading characters of the raw key stored in clear so admins can tell keys apart.
_DISPLAY_PREFIX_LENGTH = 12
# Re-stamping last_used_at on every call would turn each read into a write.
_LAST_USED_RESOLUTION = timedelta(seconds=60)
API_CALL_METRIC = "api_call"
KEY_EMAIL_DOMAIN = "keys.quorum.invalid"


def is_api_key_token(token: str) -> bool:
    return token.startswith(_RAW_KEY_PREFIX)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


class ApiKeyService:
    def __init__(
        self,
        *,
        api_key_repo: ApiKeyRepository | None = None,
        usage_repo: UsageRepository | None = None,
        audit: AuditService | None = None,
    ) -> None:
        self._api_key_repo = api_key_repo or ApiKeyRepository()
        self._usage_repo = usage_repo or UsageRepository()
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
        bad = unknown_scopes(scopes)
        if bad:
            raise ValidationFailedError(f"Unknown API key scopes: {', '.join(bad)}")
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

    async def authenticate(self, session: AsyncSession, raw_key: str) -> AuthContext:
        """Resolve ``raw_key`` to an auth context and set the org context, as Clerk does.

        Looks the key up by its display prefix, compares the stored hash in constant
        time, and rejects revoked or expired keys. Records ``last_used_at`` and one
        ``api_call`` usage row. Raises ``AuthenticationError`` with one generic message
        for every failure so a caller cannot tell which part was wrong.
        """
        if not is_api_key_token(raw_key) or len(raw_key) < _DISPLAY_PREFIX_LENGTH:
            raise AuthenticationError("Invalid API key")

        presented_hash = hash_api_key(raw_key)
        await set_api_key_lookup(session, presented_hash)
        candidates = await self._api_key_repo.list_by_prefix(
            session, raw_key[:_DISPLAY_PREFIX_LENGTH]
        )
        now = datetime.now(UTC)
        match = next(
            (
                key
                for key in candidates
                if hmac.compare_digest(key.key_hash.encode(), presented_hash.encode())
            ),
            None,
        )
        if match is None or (match.expires_at is not None and match.expires_at <= now):
            raise AuthenticationError("Invalid API key")

        # From here on the request is an ordinary tenant request: same RLS context the
        # Clerk path sets, so writes below and everything downstream are org-scoped.
        await set_org_context(session, match.org_id)
        if match.last_used_at is None or now - match.last_used_at > _LAST_USED_RESOLUTION:
            await self._api_key_repo.touch_last_used(
                session, org_id=match.org_id, key_id=match.id, at=now
            )
        await self._usage_repo.create(session, org_id=match.org_id, metric=API_CALL_METRIC)

        scopes = expand_scopes(match.scopes or [])
        return AuthContext(
            user_id=match.created_by,
            org_id=match.org_id,
            role=str(Role.ANALYST if RUNS_WRITE in scopes else Role.VIEWER),
            email=f"{match.key_prefix}@{KEY_EMAIL_DOMAIN}",
            scopes=scopes,
            api_key_id=match.id,
        )
