from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from quorum.api.deps import CurrentOrg, DbSession, SettingsDep, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.evidence_service import EvidenceService
from quorum.services.ingestion_service import IngestionService

router = APIRouter(prefix="/ingestion", tags=["ingestion"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]

DEFAULT_SOURCES = ["yahoo_finance", "sec_edgar", "news", "social"]
# "mock_vendor" is the labeled demo vendor: only registered when QUORUM_MOCK_VENDOR=1
# (never in production); otherwise it reports "Unknown source".
IngestionSourceName = Literal["yahoo_finance", "sec_edgar", "news", "social", "mock_vendor"]


class CreateIngestionRunRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=32)
    sources: list[IngestionSourceName] = Field(default_factory=lambda: list(DEFAULT_SOURCES))


class CreateIngestionRunResponse(BaseModel):
    run_id: UUID


class IngestionRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticker_symbol: str
    status: str
    sources: list[str]
    stats: dict
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class EvidenceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_type: str
    source_ref: str
    span: str | None
    content: str
    retrieved_at: datetime
    stub: bool = False
    credibility_score: float | None = None
    license: str = "public"
    redistributable: bool = True
    document_id: UUID | None = None
    page: int | None = None


def _evidence_response(row) -> EvidenceItemResponse:
    metadata = dict(row.metadata_ or {})
    return EvidenceItemResponse(
        id=row.id,
        source_type=row.source_type,
        source_ref=row.source_ref,
        span=row.span,
        content=row.content,
        retrieved_at=row.retrieved_at,
        stub=bool(metadata.get("stub")),
        credibility_score=(
            float(metadata["credibility_score"])
            if isinstance(metadata.get("credibility_score"), (int, float))
            else None
        ),
        license=row.license,
        redistributable=row.redistributable,
        document_id=row.document_id,
        page=row.page,
    )


class BatchEvidenceRequest(BaseModel):
    ids: list[UUID] = Field(default_factory=list, max_length=100)


def _get_ingestion_service() -> IngestionService:
    return IngestionService()


def _get_evidence_service() -> EvidenceService:
    return EvidenceService()


async def enqueue_ingestion_job(
    settings: SettingsDep,
    *,
    run_id: UUID,
    org_id: UUID,
    ticker: str,
    sources: list[str],
) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(
            "ingest_ticker_task",
            str(run_id),
            str(org_id),
            ticker.upper().strip(),
            sources,
        )
    finally:
        await pool.aclose()


@router.post(
    "/runs",
    response_model=CreateIngestionRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_ingestion_run(
    body: CreateIngestionRunRequest,
    org: AnalystOrAbove,
    db: DbSession,
    settings: SettingsDep,
) -> CreateIngestionRunResponse:
    service = _get_ingestion_service()
    run = await service.create_pending_run(
        db,
        org.org_id,
        body.ticker,
        list(body.sources),
        run_id=uuid4(),
    )

    try:
        await enqueue_ingestion_job(
            settings,
            run_id=run.id,
            org_id=org.org_id,
            ticker=body.ticker,
            sources=list(body.sources),
        )
    except Exception as exc:
        await service.mark_run_failed(
            db, run.id, f"Failed to enqueue ingestion job: {exc}", org_id=org.org_id
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ingestion queue unavailable",
        ) from exc

    return CreateIngestionRunResponse(run_id=run.id)


@router.get("/runs/{run_id}", response_model=IngestionRunResponse)
async def get_ingestion_run(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
) -> IngestionRunResponse:
    run = await _get_ingestion_service().get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion run not found")
    return IngestionRunResponse.model_validate(run)


@router.get("/runs/{run_id}/evidence", response_model=list[EvidenceItemResponse])
async def list_ingestion_run_evidence(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
) -> list[EvidenceItemResponse]:
    run = await _get_ingestion_service().get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion run not found")

    evidence_service = _get_evidence_service()
    rows = await evidence_service.list_by_run(db, run_id, org_id=org.org_id)
    return [_evidence_response(row) for row in rows]


@router.post("/evidence/batch", response_model=list[EvidenceItemResponse])
async def batch_get_evidence(
    body: BatchEvidenceRequest,
    org: CurrentOrg,
    db: DbSession,
) -> list[EvidenceItemResponse]:
    if not body.ids:
        return []

    evidence_service = _get_evidence_service()
    rows = await evidence_service.get_by_ids(db, org.org_id, body.ids)
    return [_evidence_response(row) for row in rows]


@router.get("/evidence", response_model=list[EvidenceItemResponse])
async def list_evidence_for_ticker(
    org: CurrentOrg,
    db: DbSession,
    ticker: str,
) -> list[EvidenceItemResponse]:
    evidence_service = _get_evidence_service()
    rows = await evidence_service.list_for_ticker(db, org.org_id, ticker)
    return [_evidence_response(row) for row in rows]
