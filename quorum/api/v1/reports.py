from datetime import datetime
from typing import Annotated
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import CurrentAuth, CurrentOrg, DbSession, SettingsDep, require_role
from quorum.config import Settings
from quorum.domain.auth import OrgContext
from quorum.domain.enums import AuditAction, AuditResourceType, Role
from quorum.infra.email_client import get_email_client
from quorum.services.audit_service import AuditService
from quorum.services.auth_service import is_placeholder_email
from quorum.services.report_service import ReportFormat, ReportService

router = APIRouter(prefix="/reports", tags=["reports"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class GenerateReportRequest(BaseModel):
    format: ReportFormat = "pdf"
    send_email: bool = False
    email: str | None = None


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_run_id: UUID
    format: str
    expires_at: datetime
    watermark: str
    created_at: datetime
    download_url: str
    email_status: str | None = None


class SendReportRequest(BaseModel):
    email: str | None = None


class SendReportResponse(BaseModel):
    status: str
    email: str
    provider: str | None = None


def _get_report_service() -> ReportService:
    return ReportService()


def _get_audit_service() -> AuditService:
    return AuditService()


def _normalize_email(value: str) -> str:
    if is_placeholder_email(value):
        # Synthesized at sign-in when Clerk gave us no email claim. Queueing it
        # would report success and then hard-bounce, so refuse up front.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "No deliverable email is on file for your account. Pass an explicit "
                "email address, or add an email claim to your Clerk JWT template."
            ),
        )
    try:
        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid email: {value}",
        ) from exc


async def _enqueue_report_email(
    settings: Settings,
    *,
    report_id: UUID,
    org_id: UUID,
    to_email: str,
) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(
            "send_report_email_task",
            str(report_id),
            str(org_id),
            to_email,
        )
    finally:
        await pool.aclose()


@router.post("/{run_id}", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def generate_report(
    run_id: UUID,
    body: GenerateReportRequest,
    org: AnalystOrAbove,
    auth: CurrentAuth,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[ReportService, Depends(_get_report_service)],
    audit: Annotated[AuditService, Depends(_get_audit_service)],
) -> ReportResponse:
    try:
        report = await service.generate_report(
            db,
            org.org_id,
            run_id,
            format=body.format,
            actor_user_id=org.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    email_status: str | None = None
    if body.send_email:
        to_email = _normalize_email(body.email or auth.email)
        await _enqueue_report_email(
            settings,
            report_id=report.id,
            org_id=org.org_id,
            to_email=to_email,
        )
        await audit.record(
            db,
            org.org_id,
            AuditAction.REPORT_SHARED,
            AuditResourceType.REPORT,
            actor_user_id=org.user_id,
            resource_id=report.id,
            metadata={"email": to_email, "channel": "email"},
        )
        email_status = f"queued:{get_email_client().provider}"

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
        email_status=email_status,
    )


@router.post(
    "/{report_id}/send",
    response_model=SendReportResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_report(
    report_id: UUID,
    body: SendReportRequest,
    org: AnalystOrAbove,
    auth: CurrentAuth,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[ReportService, Depends(_get_report_service)],
    audit: Annotated[AuditService, Depends(_get_audit_service)],
) -> SendReportResponse:
    report = await service.get_report(db, org.org_id, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")

    to_email = _normalize_email(body.email or auth.email)
    await _enqueue_report_email(
        settings,
        report_id=report_id,
        org_id=org.org_id,
        to_email=to_email,
    )
    await audit.record(
        db,
        org.org_id,
        AuditAction.REPORT_SHARED,
        AuditResourceType.REPORT,
        actor_user_id=org.user_id,
        resource_id=report_id,
        metadata={"email": to_email, "channel": "email"},
    )
    return SendReportResponse(
        status="queued",
        email=to_email,
        provider=get_email_client().provider,
    )


@router.get("/{report_id}/download")
async def download_report(
    report_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[ReportService, Depends(_get_report_service)],
) -> Response:
    result = await service.get_report_content(db, org.org_id, report_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    report_row, body, media_type, filename = result
    return Response(
        content=body,
        media_type=media_type,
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
