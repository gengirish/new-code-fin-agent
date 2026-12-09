from datetime import datetime
from typing import Annotated
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import CurrentOrg, DbSession, SettingsDep, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.errors import PayloadTooLargeError
from quorum.services.document_service import DocumentService

router = APIRouter(prefix="/documents", tags=["documents"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    tickers: list[str]
    document_date: datetime | None
    status: str
    error_message: str | None
    page_count: int | None
    chunk_count: int | None
    created_at: datetime
    duplicate: bool = False


def _get_document_service() -> DocumentService:
    return DocumentService()


async def enqueue_document_job(settings: SettingsDep, *, document_id: UUID, org_id: UUID) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job("process_document_task", str(document_id), str(org_id))
    finally:
        await pool.aclose()


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    response: Response,
    org: AnalystOrAbove,
    db: DbSession,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    tickers: Annotated[str, Form(description="Comma-separated tickers this document covers")] = "",
    document_date: Annotated[datetime | None, Form()] = None,
) -> DocumentResponse:
    service = _get_document_service()
    # Read one byte past the limit so an oversized body is rejected without buffering it all.
    data = await file.read(settings.document_max_bytes + 1)
    if len(data) > settings.document_max_bytes:
        limit_mb = settings.document_max_bytes // (1024 * 1024)
        raise PayloadTooLargeError(f"File exceeds the {limit_mb} MB limit")
    document, duplicate = await service.upload(
        db,
        org.org_id,
        filename=file.filename or "",
        declared_content_type=file.content_type,
        data=data,
        tickers=tickers,
        document_date=document_date,
        actor_user_id=org.user_id,
    )
    if duplicate:
        response.status_code = status.HTTP_200_OK
    else:
        try:
            await enqueue_document_job(settings, document_id=document.id, org_id=org.org_id)
        except Exception as exc:
            await service.mark_failed(db, org.org_id, document.id, "Processing queue unavailable")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document processing queue unavailable",
            ) from exc
    payload = DocumentResponse.model_validate(document)
    payload.duplicate = duplicate
    return payload


@router.get("", response_model=list[DocumentResponse])
async def list_documents(org: CurrentOrg, db: DbSession) -> list[DocumentResponse]:
    rows = await _get_document_service().list_documents(db, org.org_id)
    return [DocumentResponse.model_validate(row) for row in rows]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(document_id: UUID, org: CurrentOrg, db: DbSession) -> DocumentResponse:
    row = await _get_document_service().get_document(db, org.org_id, document_id)
    return DocumentResponse.model_validate(row)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: UUID, org: AnalystOrAbove, db: DbSession) -> Response:
    await _get_document_service().delete_document(
        db, org.org_id, document_id, actor_user_id=org.user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
