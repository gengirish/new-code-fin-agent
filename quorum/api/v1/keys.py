from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import AuditAction, AuditResourceType, Role
from quorum.repositories.api_key import ApiKeyRepository
from quorum.services.audit_service import AuditService

router = APIRouter(prefix="/keys", tags=["api-keys"])

AdminOrManager = Annotated[OrgContext, Depends(require_role(Role.ADMIN, Role.MANAGER))]


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(default_factory=lambda: ["read"])


class ApiKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    key_prefix: str
    scopes: list[str]
    created_by: UUID | None
    created_at: datetime


class CreateApiKeyResponse(ApiKeyResponse):
    key: str


def _get_api_key_repo() -> ApiKeyRepository:
    return ApiKeyRepository()


def _get_audit_service() -> AuditService:
    return AuditService()


@router.post("", response_model=CreateApiKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: CreateApiKeyRequest,
    org: AdminOrManager,
    db: DbSession,
    audit: Annotated[AuditService, Depends(_get_audit_service)],
) -> CreateApiKeyResponse:
    repo = _get_api_key_repo()
    api_key, raw_key = await repo.create(
        db,
        org_id=org.org_id,
        name=body.name,
        scopes=body.scopes,
        created_by=org.user_id,
    )
    await audit.record(
        db,
        org.org_id,
        AuditAction.API_KEY_CREATED,
        AuditResourceType.API_KEY,
        actor_user_id=org.user_id,
        resource_id=api_key.id,
        metadata={"name": body.name, "scopes": body.scopes, "key_prefix": api_key.key_prefix},
    )
    base = ApiKeyResponse.model_validate(api_key)
    return CreateApiKeyResponse(**base.model_dump(), key=raw_key)


@router.get("", response_model=list[ApiKeyResponse])
async def list_api_keys(org: AdminOrManager, db: DbSession) -> list[ApiKeyResponse]:
    repo = _get_api_key_repo()
    keys = await repo.list_by_org(db, org.org_id)
    return [ApiKeyResponse.model_validate(key) for key in keys]


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: UUID,
    org: AdminOrManager,
    db: DbSession,
    audit: Annotated[AuditService, Depends(_get_audit_service)],
) -> None:
    repo = _get_api_key_repo()
    revoked = await repo.revoke(db, key_id=key_id, org_id=org.org_id)
    if revoked is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    await audit.record(
        db,
        org.org_id,
        AuditAction.API_KEY_REVOKED,
        AuditResourceType.API_KEY,
        actor_user_id=org.user_id,
        resource_id=key_id,
        metadata={"name": revoked.name, "key_prefix": revoked.key_prefix},
    )
