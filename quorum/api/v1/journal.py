from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import DbSession, require_role, require_scope
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.scopes import JOURNAL_READ
from quorum.services.memory_service import MemoryService

router = APIRouter(prefix="/journal", tags=["journal"])

# Reachable by Clerk users of any role and by API keys holding ``journal:read``.
ViewerOrAbove = Annotated[
    OrgContext,
    Depends(
        require_scope(
            JOURNAL_READ,
            roles=(Role.VIEWER, Role.ANALYST, Role.MANAGER, Role.ADMIN),
        )
    ),
]

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class OutcomeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    horizon: str
    realized_return: float
    benchmark_return: float
    was_correct: bool
    # "price_series" or "stub"; null for rows not yet backfilled.
    returns_source: str | None = None
    measured_at: datetime


class LessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    text: str
    # "google" or "stub"; null for rows not yet backfilled.
    embedding_source: str | None = None
    created_at: datetime


class DecisionSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_run_id: UUID
    ticker: str
    action: str
    conviction: float
    thesis_summary: str
    dissent_summary: str
    decided_at: datetime
    shipped_to: str | None = None
    shipped_at: datetime | None = None
    # P(beats benchmark over 3m); null when the PM produced none (e.g. human override).
    # Flags explain anomalies ("stub", "clamped", "inconsistent_with_rating", ...).
    p_outperform: float | None = None
    p_outperform_flags: list[str] = []
    # "track_record_auto" for the internal track-record org; null when a human finalized.
    finalization_source: str | None = None
    created_at: datetime


class ShipDecisionRequest(BaseModel):
    destination: Literal["ic", "client", "internal"]


class DecisionDetailResponse(BaseModel):
    decision: DecisionSummaryResponse
    outcomes: list[OutcomeResponse]
    lesson: LessonResponse | None


class DecisionListResponse(BaseModel):
    items: list[DecisionDetailResponse]
    total: int
    limit: int
    offset: int


class CalibrationResponse(BaseModel):
    hit_rate: float
    total_outcomes: int
    correct_outcomes: int
    by_horizon: dict[str, float]
    rolling_30d_accuracy: float


def _get_memory_service() -> MemoryService:
    return MemoryService()


def _to_detail(item: dict) -> DecisionDetailResponse:
    decision = item["decision"]
    lesson = item.get("lesson")
    return DecisionDetailResponse(
        decision=DecisionSummaryResponse.model_validate(decision),
        outcomes=[OutcomeResponse.model_validate(o) for o in item.get("outcomes", [])],
        lesson=LessonResponse.model_validate(lesson) if lesson is not None else None,
    )


@router.get("/decisions", response_model=DecisionListResponse)
async def list_decisions(
    org: ViewerOrAbove,
    db: DbSession,
    service: Annotated[MemoryService, Depends(_get_memory_service)],
    ticker: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> DecisionListResponse:
    journal = await service.get_journal(
        db,
        org.org_id,
        ticker=ticker,
        limit=limit,
        offset=offset,
    )
    return DecisionListResponse(
        items=[_to_detail(item) for item in journal["items"]],
        total=journal["total"],
        limit=journal["limit"],
        offset=journal["offset"],
    )


@router.get("/decisions/{decision_id}", response_model=DecisionDetailResponse)
async def get_decision(
    decision_id: UUID,
    org: ViewerOrAbove,
    db: DbSession,
    service: Annotated[MemoryService, Depends(_get_memory_service)],
) -> DecisionDetailResponse:
    detail = await service.get_decision_detail(db, org.org_id, decision_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Decision not found")
    return _to_detail(detail)


@router.post("/decisions/{decision_id}/ship", response_model=DecisionDetailResponse)
async def ship_decision(
    decision_id: UUID,
    body: ShipDecisionRequest,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[MemoryService, Depends(_get_memory_service)],
) -> DecisionDetailResponse:
    detail = await service.ship_decision(db, org.org_id, decision_id, body.destination)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Decision not found")
    return _to_detail(detail)


@router.get("/calibration", response_model=CalibrationResponse)
async def get_calibration(
    org: ViewerOrAbove,
    db: DbSession,
    service: Annotated[MemoryService, Depends(_get_memory_service)],
) -> CalibrationResponse:
    stats = await service.get_calibration_stats(db, org.org_id)
    return CalibrationResponse(
        hit_rate=float(stats["hit_rate"]),
        total_outcomes=int(stats["total_outcomes"]),
        correct_outcomes=int(stats["correct_outcomes"]),
        by_horizon={str(k): float(v) for k, v in stats["by_horizon"].items()},
        rolling_30d_accuracy=float(stats["rolling_30d_accuracy"]),
    )
