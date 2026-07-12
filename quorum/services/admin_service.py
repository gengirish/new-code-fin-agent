"""Admin-only org management — members and audit log."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.infra.db import set_org_context
from quorum.repositories.audit_log import AuditLogRepository
from quorum.repositories.membership import MembershipRepository


class AdminService:
    def __init__(
        self,
        *,
        membership_repo: MembershipRepository | None = None,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._membership_repo = membership_repo or MembershipRepository()
        self._audit_repo = audit_repo or AuditLogRepository()

    async def list_members(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> list[dict[str, object]]:
        await set_org_context(session, org_id)
        rows = await self._membership_repo.list_org_members_with_users(session, org_id)
        return [
            {
                "membership_id": str(membership.id),
                "user_id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": membership.role,
                "created_at": membership.created_at.isoformat(),
            }
            for membership, user in rows
        ]

    async def list_audit_log(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        action: str | None = None,
    ) -> list[dict[str, object]]:
        await set_org_context(session, org_id)
        entries = await self._audit_repo.list_by_org(
            session,
            org_id,
            limit=limit,
            offset=offset,
            action=action,
        )
        return [
            {
                "id": str(entry.id),
                "actor_user_id": str(entry.actor_user_id) if entry.actor_user_id else None,
                "action": entry.action,
                "resource_type": entry.resource_type,
                "resource_id": str(entry.resource_id) if entry.resource_id else None,
                "metadata": entry.metadata_,
                "created_at": entry.created_at.isoformat(),
            }
            for entry in entries
        ]
