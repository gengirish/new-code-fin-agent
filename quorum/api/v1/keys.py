from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.scopes import ISSUABLE_SCOPES
from quorum.services.api_key_service import ApiKeyService

router = APIRouter(prefix="/keys", tags=["api-keys"])

AdminOrManager = Annotated[OrgContext, Depends(require_role(Role.ADMIN, Role.MANAGER))]


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(default_factory=lambda: ["read"])

    @field_validator("scopes")
    @classmethod
    def _known_scopes(cls, scopes: list[str]) -> list[str]:
        unknown = sorted(set(scopes) - ISSUABLE_SCOPES)
        if unknown:
            msg = f"Unknown scopes: {', '.join(unknown)}"
            raise ValueError(msg)
        return scopes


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


def _get_api_key_service() -> ApiKeyService:
    return ApiKeyService()


ApiKeyServiceDep = Annotated[ApiKeyService, Depends(_get_api_key_service)]


@router.post("", response_model=CreateApiKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: CreateApiKeyRequest,
    org: AdminOrManager,
    db: DbSession,
    service: ApiKeyServiceDep,
) -> CreateApiKeyResponse:
    api_key, raw_key = await service.create_key(
        db,
        org_id=org.org_id,
        actor_user_id=org.user_id,
        name=body.name,
        scopes=body.scopes,
    )
    base = ApiKeyResponse.model_validate(api_key)
    return CreateApiKeyResponse(**base.model_dump(), key=raw_key)


@router.get("", response_model=list[ApiKeyResponse])
async def list_api_keys(
    org: AdminOrManager,
    db: DbSession,
    service: ApiKeyServiceDep,
) -> list[ApiKeyResponse]:
    keys = await service.list_keys(db, org.org_id)
    return [ApiKeyResponse.model_validate(key) for key in keys]


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: UUID,
    org: AdminOrManager,
    db: DbSession,
    service: ApiKeyServiceDep,
) -> None:
    await service.revoke_key(db, key_id=key_id, org_id=org.org_id, actor_user_id=org.user_id)
