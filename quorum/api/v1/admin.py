from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.admin_service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])

AdminOnly = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]


class MemberResponse(BaseModel):
    membership_id: UUID
    user_id: UUID
    email: str
    full_name: str
    role: str
    created_at: datetime


class AuditLogEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_user_id: UUID | None
    action: str
    resource_type: str
    resource_id: UUID | None
    metadata: dict[str, Any]
    created_at: datetime


def _get_admin_service() -> AdminService:
    return AdminService()


@router.get("/members", response_model=list[MemberResponse])
async def list_members(
    org: AdminOnly,
    db: DbSession,
    service: Annotated[AdminService, Depends(_get_admin_service)],
) -> list[MemberResponse]:
    rows = await service.list_members(db, org.org_id)
    return [
        MemberResponse(
            membership_id=UUID(str(row["membership_id"])),
            user_id=UUID(str(row["user_id"])),
            email=str(row["email"]),
            full_name=str(row["full_name"]),
            role=str(row["role"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
        )
        for row in rows
    ]


@router.get("/audit-log", response_model=list[AuditLogEntryResponse])
async def list_audit_log(
    org: AdminOnly,
    db: DbSession,
    service: Annotated[AdminService, Depends(_get_admin_service)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None, max_length=100),
) -> list[AuditLogEntryResponse]:
    rows = await service.list_audit_log(
        db,
        org.org_id,
        limit=limit,
        offset=offset,
        action=action,
    )
    return [
        AuditLogEntryResponse(
            id=UUID(str(row["id"])),
            actor_user_id=UUID(str(row["actor_user_id"])) if row["actor_user_id"] else None,
            action=str(row["action"]),
            resource_type=str(row["resource_type"]),
            resource_id=UUID(str(row["resource_id"])) if row["resource_id"] else None,
            metadata=dict(row["metadata"]),  # type: ignore[arg-type]
            created_at=datetime.fromisoformat(str(row["created_at"])),
        )
        for row in rows
    ]
