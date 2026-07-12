"""Centralized append-only audit trail for compliance-sensitive actions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.models import AuditLog
from quorum.infra.request_context import get_request_id
from quorum.repositories.audit_log import AuditLogRepository


class AuditService:
    def __init__(self, *, audit_repo: AuditLogRepository | None = None) -> None:
        self._audit_repo = audit_repo or AuditLogRepository()

    async def record(
        self,
        session: AsyncSession,
        org_id: UUID,
        action: AuditAction | str,
        resource_type: AuditResourceType | str,
        *,
        actor_user_id: UUID | None = None,
        resource_id: UUID | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        payload = dict(metadata or {})
        request_id = get_request_id()
        if request_id:
            payload.setdefault("request_id", request_id)

        return await self._audit_repo.append(
            session,
            AuditLog(
                org_id=org_id,
                actor_user_id=actor_user_id,
                action=str(action),
                resource_type=str(resource_type),
                resource_id=resource_id,
                metadata_=payload,
            ),
        )
