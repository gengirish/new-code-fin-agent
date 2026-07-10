from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import CurrentOrg, DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["reports"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_run_id: UUID
    format: str
    expires_at: datetime
    watermark: str
    created_at: datetime
    download_url: str


def _get_report_service() -> ReportService:
    return ReportService()


@router.post("/{run_id}", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def generate_report(
    run_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[ReportService, Depends(_get_report_service)],
) -> ReportResponse:
    try:
        report = await service.generate_report(db, org.org_id, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    result = await service.get_report(db, org.org_id, report.id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Report error",
        )
    report_row, download_url = result
    return ReportResponse(
        id=report_row.id,
        analysis_run_id=report_row.analysis_run_id,
        format=report_row.format,
        expires_at=report_row.expires_at,
        watermark=report_row.watermark,
        created_at=report_row.created_at,
        download_url=download_url,
    )


@router.get("/{report_id}/download")
async def download_report(
    report_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[ReportService, Depends(_get_report_service)],
) -> Response:
    result = await service.get_report_html(db, org.org_id, report_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    report_row, html = result
    filename = f"quorum-report-{report_row.analysis_run_id}.html"
    return Response(
        content=html.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[ReportService, Depends(_get_report_service)],
) -> ReportResponse:
    result = await service.get_report(db, org.org_id, report_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    report_row, download_url = result
    return ReportResponse(
        id=report_row.id,
        analysis_run_id=report_row.analysis_run_id,
        format=report_row.format,
        expires_at=report_row.expires_at,
        watermark=report_row.watermark,
        created_at=report_row.created_at,
        download_url=download_url,
    )
