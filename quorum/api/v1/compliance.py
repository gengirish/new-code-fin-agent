from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.compliance_service import ComplianceService
from quorum.services.research_record_service import ResearchRecordService

router = APIRouter(prefix="/compliance", tags=["compliance"])

AdminOnly = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]
AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class DataDeletionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class DataDeletionResponse(BaseModel):
    request_id: str
    status: str
    message: str


def _get_compliance_service() -> ComplianceService:
    return ComplianceService()


def _get_research_record_service() -> ResearchRecordService:
    return ResearchRecordService()


@router.get("/runs/{run_id}/research-record")
async def export_run_research_record(
    run_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[ResearchRecordService, Depends(_get_research_record_service)],
) -> dict[str, object]:
    """Hashed research record for one completed run: claims, evidence, debate, decision,
    human review, model routes and cost. Each export is written to the audit log."""
    return await service.export_run_record(db, org.org_id, run_id, actor_user_id=org.user_id)


@router.get("/runs/{run_id}/research-record.pdf")
async def export_run_research_record_pdf(
    run_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[ResearchRecordService, Depends(_get_research_record_service)],
) -> Response:
    """The same research record as a printable PDF. The record hash is printed on every page
    and returned in ``X-Content-SHA256``; it matches the JSON export of the same run."""
    pdf, sha = await service.export_run_record_pdf(
        db, org.org_id, run_id, actor_user_id=org.user_id
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="research-record-{run_id}.pdf"',
            "X-Content-SHA256": sha,
        },
    )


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
