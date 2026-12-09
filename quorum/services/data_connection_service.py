"""Bring-your-own-credentials data connections (plan 5b).

Connect = validate against the vendor, then store envelope-encrypted. Credentials
are decrypted only inside ``resolve_credentials`` (for an ingestion run) and
``test``; no method returns them, and nothing here logs or audits their values.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import BadRequestError, NotFoundError, ServiceUnavailableError
from quorum.domain.models import OrgDataConnection
from quorum.infra.secrets_crypto import (
    CredentialCryptoError,
    KeyRing,
    decrypt_credentials,
    encrypt_credentials,
    load_key_ring,
    rewrap,
)
from quorum.ingestion.credentialed import CredentialedSource, VendorAuthError
from quorum.ingestion.registry import credentialed_sources
from quorum.repositories.data_connection import DataConnectionRepository
from quorum.services.audit_service import AuditService

logger = logging.getLogger(__name__)

# Vendors on the roadmap (plan 5c). Listed so the UI can show them; not connectable
# until each has a signed partner agreement or written confirmation (plan 5.2 rule 3).
COMING_SOON: tuple[tuple[str, str], ...] = (
    ("quartr", "Quartr"),
    ("daloopa", "Daloopa"),
    ("factset", "FactSet"),
)


@dataclass(frozen=True)
class VendorField:
    name: str
    label: str
    secret: bool


@dataclass(frozen=True)
class VendorInfo:
    vendor: str
    display_name: str
    description: str
    available: bool
    demo: bool = False
    fields: tuple[VendorField, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ConnectionView:
    """Everything the API may say about a connection. Deliberately has no secret field."""

    id: UUID
    vendor: str
    display_name: str
    status: str
    hints: dict[str, str]
    key_version: int
    last_success_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class TestResult:
    __test__ = False  # not a pytest class

    ok: bool
    status: str
    error: str | None = None


def _aad(org_id: UUID, vendor: str) -> str:
    return f"{org_id}|{vendor}"


class DataConnectionService:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        repo: DataConnectionRepository | None = None,
        audit: AuditService | None = None,
        sources: Mapping[str, CredentialedSource] | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._repo = repo or DataConnectionRepository()
        self._audit = audit or AuditService()
        self._sources: Mapping[str, CredentialedSource] = (
            sources
            if sources is not None
            else {s.source_type: s for s in credentialed_sources(self._settings)}
        )

    # -- catalog -------------------------------------------------------------

    def catalog(self) -> list[VendorInfo]:
        available = [
            VendorInfo(
                vendor=s.source_type,
                display_name=s.display_name,
                description=s.description,
                available=True,
                demo=s.demo,
                fields=tuple(VendorField(f.name, f.label, f.secret) for f in s.credential_fields),
            )
            for s in self._sources.values()
        ]
        coming = [
            VendorInfo(vendor=key, display_name=name, description="Coming soon.", available=False)
            for key, name in COMING_SOON
        ]
        return available + coming

    # -- queries -------------------------------------------------------------

    async def list_connections(self, session: AsyncSession, org_id: UUID) -> list[ConnectionView]:
        rows = await self._repo.list_by_org(session, org_id)
        return [self._view(row) for row in rows]

    # -- commands ------------------------------------------------------------

    async def connect(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        actor_user_id: UUID | None,
        vendor: str,
        credentials: Mapping[str, str],
    ) -> ConnectionView:
        source = self._source(vendor)
        ring = self._ring()
        try:
            source.validate_fields(credentials)
        except ValueError as exc:  # message names fields only, never values
            raise BadRequestError(f"Invalid credentials payload: {exc}") from None
        try:
            await source.test_connection(credentials)
        except VendorAuthError:
            raise BadRequestError("The vendor rejected these credentials") from None
        except Exception as exc:
            logger.warning(
                "Data connection test failed",
                extra={"vendor": vendor, "org_id": str(org_id), "error": type(exc).__name__},
            )
            raise ServiceUnavailableError(
                "Could not reach the vendor to verify credentials"
            ) from None

        blob, key_version = encrypt_credentials(ring, credentials, aad=_aad(org_id, vendor))
        row = await self._repo.upsert(
            session,
            org_id=org_id,
            vendor=vendor,
            encrypted_credential=blob,
            key_version=key_version,
            config={"hints": source.mask(credentials)},
            created_by=actor_user_id,
        )
        self._repo.record_success(row)
        await self._audit.record(
            session,
            org_id,
            AuditAction.DATA_CONNECTION_CONNECTED,
            AuditResourceType.DATA_CONNECTION,
            actor_user_id=actor_user_id,
            resource_id=row.id,
            metadata={"vendor": vendor, "key_version": key_version},
        )
        return self._view(row)

    async def disconnect(
        self, session: AsyncSession, *, org_id: UUID, actor_user_id: UUID | None, vendor: str
    ) -> None:
        row = await self._repo.get(session, org_id=org_id, vendor=vendor)
        if row is None:
            raise NotFoundError("Data connection not found")
        connection_id = row.id
        await self._repo.delete(session, org_id=org_id, vendor=vendor)
        await self._audit.record(
            session,
            org_id,
            AuditAction.DATA_CONNECTION_DISCONNECTED,
            AuditResourceType.DATA_CONNECTION,
            actor_user_id=actor_user_id,
            resource_id=connection_id,
            metadata={"vendor": vendor},
        )

    async def test(
        self, session: AsyncSession, *, org_id: UUID, actor_user_id: UUID | None, vendor: str
    ) -> TestResult:
        source = self._source(vendor)
        row = await self._repo.get(session, org_id=org_id, vendor=vendor)
        if row is None:
            raise NotFoundError("Data connection not found")
        ring = self._ring()
        try:
            values = decrypt_credentials(ring, row.encrypted_credential, aad=_aad(org_id, vendor))
            await source.test_connection(values)
            result = TestResult(ok=True, status="connected")
        except CredentialCryptoError:
            result = TestResult(ok=False, status="error", error="credential_unreadable")
        except VendorAuthError:
            result = TestResult(ok=False, status="auth_failed", error="vendor_auth_failed")
        except Exception as exc:
            logger.warning(
                "Data connection test errored",
                extra={"vendor": vendor, "error": type(exc).__name__},
            )
            result = TestResult(ok=False, status="error", error="vendor_unreachable")

        if result.ok:
            self._repo.record_success(row)
        else:
            self._repo.record_error(row, error=result.error or "error", status=result.status)
        await self._audit.record(
            session,
            org_id,
            AuditAction.DATA_CONNECTION_TESTED,
            AuditResourceType.DATA_CONNECTION,
            actor_user_id=actor_user_id,
            resource_id=row.id,
            metadata={"vendor": vendor, "ok": result.ok, "error": result.error},
        )
        return result

    # -- ingestion hooks -----------------------------------------------------

    async def resolve_credentials(
        self, session: AsyncSession, org_id: UUID, vendors: list[str]
    ) -> dict[str, dict[str, str]]:
        """Decrypted credentials for ``vendors`` this org has connected (others omitted).

        For the ingestion service only; the result must go straight to the
        orchestrator and never be logged, stored or returned.
        """
        resolved: dict[str, dict[str, str]] = {}
        if not vendors:
            return resolved
        try:
            ring = self._ring()
        except ServiceUnavailableError:
            logger.warning("Data connection key not configured; licensed sources skipped")
            return resolved
        for vendor in vendors:
            row = await self._repo.get(session, org_id=org_id, vendor=vendor)
            if row is None:
                continue
            try:
                resolved[vendor] = decrypt_credentials(
                    ring, row.encrypted_credential, aad=_aad(org_id, vendor)
                )
            except CredentialCryptoError:
                self._repo.record_error(row, error="credential_unreadable", status="error")
        return resolved

    async def record_sync(
        self, session: AsyncSession, org_id: UUID, outcomes: Mapping[str, str | None]
    ) -> None:
        """Record per-vendor fetch results (``None`` = success, else a fixed error code)."""
        for vendor, error in outcomes.items():
            row = await self._repo.get(session, org_id=org_id, vendor=vendor)
            if row is None:
                continue
            if error is None:
                self._repo.record_success(row)
            else:
                status = "auth_failed" if error == "vendor_auth_failed" else "error"
                self._repo.record_error(row, error=error, status=status)

    async def rewrap_stale(self, session: AsyncSession, org_id: UUID) -> int:
        """Re-wrap this org's blobs under the active master key. Returns rows rotated."""
        ring = self._ring()
        rotated = 0
        for row in await self._repo.list_by_org(session, org_id):
            if row.key_version == ring.active_version:
                continue
            blob, version = rewrap(ring, row.encrypted_credential, aad=_aad(org_id, row.vendor))
            self._repo.replace_blob(row, encrypted_credential=blob, key_version=version)
            rotated += 1
        return rotated

    # -- helpers -------------------------------------------------------------

    def _source(self, vendor: str) -> CredentialedSource:
        source = self._sources.get(vendor)
        if source is None:
            raise NotFoundError("Unknown or unavailable data vendor")
        return source

    def _ring(self) -> KeyRing:
        try:
            return load_key_ring(self._settings)
        except CredentialCryptoError:
            raise ServiceUnavailableError(
                "Data connections are not configured on this deployment"
            ) from None

    def _view(self, row: OrgDataConnection) -> ConnectionView:
        source = self._sources.get(row.vendor)
        hints = (row.config or {}).get("hints", {})
        return ConnectionView(
            id=row.id,
            vendor=row.vendor,
            display_name=source.display_name if source else row.vendor,
            status=row.status,
            hints=dict(hints),
            key_version=row.key_version,
            last_success_at=row.last_success_at,
            last_error=row.last_error,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
