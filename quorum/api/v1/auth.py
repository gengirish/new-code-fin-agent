from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr

from quorum.api.deps import CurrentAuth, CurrentOrg

router = APIRouter(prefix="/auth", tags=["auth"])


class MeResponse(BaseModel):
    user_id: UUID
    org_id: UUID
    role: str
    email: EmailStr


@router.get("/me", response_model=MeResponse)
async def get_me(auth: CurrentAuth, org: CurrentOrg) -> MeResponse:
    return MeResponse(
        user_id=auth.user_id,
        org_id=org.org_id,
        role=org.role,
        email=auth.email,
    )
