from datetime import datetime
from typing import Annotated
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.api.deps import CurrentOrg, DbSession, SettingsDep, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.models import ClaimEvidence
from quorum.infra.redis_client import get_redis
from quorum.infra.run_stream import run_stream as sse_run_stream
from quorum.services.analysis_service import AnalysisService

router = APIRouter(prefix="/analysis", tags=["analysis"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class CreateAnalysisRunRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=32)


class CreateAnalysisRunResponse(BaseModel):
    run_id: UUID


class AnalysisRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticker_symbol: str
    status: str
    mode: str
    conviction: float | None
    started_at: datetime
    completed_at: datetime | None


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent: str
    text: str
    stance: str
    confidence: float
    evidence_ids: list[UUID]


def _get_analysis_service() -> AnalysisService:
    return AnalysisService()


async def enqueue_analysis_job(
    settings: SettingsDep,
    *,
    run_id: UUID,
    org_id: UUID,
    ticker: str,
) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(
            "run_analysis_task",
            str(run_id),
            str(org_id),
            ticker.upper().strip(),
        )
    finally:
        await pool.aclose()


async def _evidence_ids_by_claim(
    session: AsyncSession,
    claim_ids: list[UUID],
) -> dict[UUID, list[UUID]]:
    if not claim_ids:
        return {}
    result = await session.execute(
        select(ClaimEvidence.claim_id, ClaimEvidence.evidence_id).where(
            ClaimEvidence.claim_id.in_(claim_ids)
        )
    )
    mapping: dict[UUID, list[UUID]] = {claim_id: [] for claim_id in claim_ids}
    for claim_id, evidence_id in result.all():
        mapping[claim_id].append(evidence_id)
    return mapping


@router.post(
    "/runs",
    response_model=CreateAnalysisRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_analysis_run(
    body: CreateAnalysisRunRequest,
    org: AnalystOrAbove,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> CreateAnalysisRunResponse:
    run_id, _status = await service.create_run(db, org.org_id, body.ticker)

    try:
        await enqueue_analysis_job(
            settings,
            run_id=run_id,
            org_id=org.org_id,
            ticker=body.ticker,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis queue unavailable",
        ) from exc

    return CreateAnalysisRunResponse(run_id=run_id)


@router.get("/runs/{run_id}", response_model=AnalysisRunResponse)
async def get_analysis_run(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> AnalysisRunResponse:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")
    return AnalysisRunResponse.model_validate(run)


@router.get("/runs/{run_id}/claims", response_model=list[ClaimResponse])
async def list_analysis_run_claims(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> list[ClaimResponse]:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")

    claims = await service.list_claims(db, org.org_id, run_id)
    evidence_map = await _evidence_ids_by_claim(db, [claim.id for claim in claims])
    return [
        ClaimResponse(
            id=claim.id,
            agent=claim.agent,
            text=claim.text,
            stance=claim.stance,
            confidence=claim.confidence,
            evidence_ids=evidence_map.get(claim.id, []),
        )
        for claim in claims
    ]


@router.get("/runs/{run_id}/stream")
async def stream_analysis_run(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> StreamingResponse:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")

    return StreamingResponse(
        sse_run_stream(get_redis(settings), str(run_id)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
