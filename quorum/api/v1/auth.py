from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from quorum.api.deps import AuthServiceDep, CurrentAuth, CurrentOrg, DbSession, SettingsDep
from quorum.repositories.organization import OrganizationRepository

router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
_org_repo = OrganizationRepository()


class MeResponse(BaseModel):
    user_id: UUID
    org_id: UUID
    role: str
    # Persisted, already-validated address. Deliberately not EmailStr: outbound
    # validation of a stored value turns a bad row into a 500 on a core endpoint,
    # and email-validator rejects RFC 6761 reserved TLDs such as `.local`.
    email: str
    org_name: str | None = None
    clerk_org_id: str | None = None


class SyncRequest(BaseModel):
    org_name: str | None = Field(default=None, max_length=255)
    org_slug: str | None = Field(default=None, max_length=100)


class SyncResponse(BaseModel):
    user_id: UUID
    org_id: UUID
    org_name: str
    role: str
    clerk_org_id: str


@router.get("/me", response_model=MeResponse)
async def get_me(auth: CurrentAuth, org: CurrentOrg, db: DbSession) -> MeResponse:
    organization = await _org_repo.get_by_id(db, org.org_id)
    clerk_org_id: str | None = None
    org_name: str | None = None
    if organization is not None:
        org_name = organization.name
        clerk_org_id = organization.settings.get("clerk_org_id")

    return MeResponse(
        user_id=auth.user_id,
        org_id=org.org_id,
        role=org.role,
        email=auth.email,
        org_name=org_name,
        clerk_org_id=clerk_org_id,
    )


@router.post("/sync", response_model=SyncResponse)
async def sync_clerk_org(
    body: SyncRequest,
    settings: SettingsDep,
    db: DbSession,
    auth_service: AuthServiceDep,
    credentials: BearerCredentials,
) -> SyncResponse:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )

    ctx = await auth_service.sync_clerk_org(
        db,
        settings,
        credentials.credentials,
        org_name=body.org_name,
        org_slug=body.org_slug,
    )
    organization = await _org_repo.get_by_id(db, ctx.org_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Synced organization could not be loaded",
        )

    clerk_org_id = str(organization.settings.get("clerk_org_id", ""))
    return SyncResponse(
        user_id=ctx.user_id,
        org_id=ctx.org_id,
        org_name=organization.name,
        role=ctx.role,
        clerk_org_id=clerk_org_id,
    )
