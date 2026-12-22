from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict

from quorum.api.deps import DbSession, require_role, require_scope
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.outcome_scoring import (
    OutcomeResult,
    UnscoredReason,
    finite_or_none,
    stored_result,
)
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
    id: UUID
    horizon: str
    # null when the stored value is missing or non-finite (never NaN on the wire).
    realized_return: float | None
    benchmark_return: float | None
    benchmark_symbol: str | None = None
    # Stored flag; read `result` instead — an UNSCORED outcome is neither hit nor miss.
    was_correct: bool
    result: OutcomeResult
    unscored_reason: UnscoredReason | None = None
    # "price_series" or "stub"; null for rows not yet backfilled.
    returns_source: str | None = None
    measured_at: datetime

    @classmethod
    def from_row(cls, row: object) -> OutcomeResponse:
        realized = getattr(row, "realized_return", None)
        benchmark = getattr(row, "benchmark_return", None)
        returns_source = getattr(row, "returns_source", None)
        was_correct = bool(getattr(row, "was_correct", False))
        result, reason = stored_result(
            realized=realized,
            benchmark=benchmark,
            returns_source=returns_source,
            was_correct=was_correct,
        )
        return cls(
            id=row.id,  # type: ignore[attr-defined]
            horizon=row.horizon,  # type: ignore[attr-defined]
            realized_return=finite_or_none(realized),
            benchmark_return=finite_or_none(benchmark),
            benchmark_symbol=getattr(row, "benchmark_symbol", None),
            was_correct=was_correct,
            result=result,
            unscored_reason=reason,
            returns_source=returns_source,
            measured_at=row.measured_at,  # type: ignore[attr-defined]
        )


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
    # Null when a human finalized. "track_record_auto" for the internal track-record org;
    # "autopilot_auto_approved" / "stub_auto_approved" when no human approved it (QA D9).
    finalization_source: str | None = None
    created_at: datetime


class ShipDecisionRequest(BaseModel):
    destination: Literal["ic", "client", "internal"]


class DecisionDetailResponse(BaseModel):
    decision: DecisionSummaryResponse
    outcomes: list[OutcomeResponse]
    lesson: LessonResponse | None
    # Full debate theses, detail endpoint only (QA D4); null in list responses.
    bull_case: str | None = None
    bear_case: str | None = None


class DecisionListResponse(BaseModel):
    items: list[DecisionDetailResponse]
    total: int
    limit: int
    offset: int


class CalibrationCohortResponse(BaseModel):
    hit_rate: float | None
    total_outcomes: int
    scored_outcomes: int
    correct_outcomes: int


class CalibrationResponse(BaseModel):
    # Rates are over scored outcomes only; null until at least one is scored.
    hit_rate: float | None
    total_outcomes: int
    scored_outcomes: int
    unscored_outcomes: int
    correct_outcomes: int
    by_horizon: dict[str, float]
    rolling_30d_accuracy: float | None
    # Decisions no human approved (QA D9): reported here, excluded from every rate above.
    auto_approved: CalibrationCohortResponse | None = None


def _get_memory_service() -> MemoryService:
    return MemoryService()


def _to_detail(item: dict) -> DecisionDetailResponse:
    decision = item["decision"]
    lesson = item.get("lesson")
    return DecisionDetailResponse(
        decision=DecisionSummaryResponse.model_validate(decision),
        outcomes=[OutcomeResponse.from_row(o) for o in item.get("outcomes", [])],
        lesson=LessonResponse.model_validate(lesson) if lesson is not None else None,
        bull_case=item.get("bull_case"),
        bear_case=item.get("bear_case"),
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
        hit_rate=stats["hit_rate"],
        total_outcomes=int(stats["total_outcomes"]),
        scored_outcomes=int(stats["scored_outcomes"]),
        unscored_outcomes=int(stats["unscored_outcomes"]),
        correct_outcomes=int(stats["correct_outcomes"]),
        by_horizon={str(k): float(v) for k, v in stats["by_horizon"].items()},
        rolling_30d_accuracy=stats["rolling_30d_accuracy"],
        auto_approved=CalibrationCohortResponse.model_validate(stats["auto_approved"]),
    )
