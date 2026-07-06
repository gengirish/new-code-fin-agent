from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.compliance_service import ComplianceService

router = APIRouter(prefix="/compliance", tags=["compliance"])

AdminOnly = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]


class DataDeletionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class DataDeletionResponse(BaseModel):
    request_id: str
    status: str
    message: str


def _get_compliance_service() -> ComplianceService:
    return ComplianceService()


@router.get("/export")
async def export_org_data(
    org: AdminOnly,
    db: DbSession,
    service: Annotated[ComplianceService, Depends(_get_compliance_service)],
) -> dict[str, object]:
    return await service.export_org_data(
        db,
        org.org_id,
        actor_user_id=org.user_id,
    )


@router.post(
    "/data-deletion-request",
    response_model=DataDeletionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_data_deletion(
    body: DataDeletionRequest,
    org: AdminOnly,
    db: DbSession,
    service: Annotated[ComplianceService, Depends(_get_compliance_service)],
) -> JSONResponse:
    result = await service.request_data_deletion(
        db,
        org.org_id,
        actor_user_id=org.user_id,
        reason=body.reason,
    )
    payload = DataDeletionResponse(
        request_id=str(result["request_id"]),
        status=str(result["status"]),
        message=str(result["message"]),
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=payload.model_dump(),
    )
