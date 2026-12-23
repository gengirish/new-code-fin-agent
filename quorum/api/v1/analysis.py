from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from quorum.api.deps import CurrentOrg, DbSession, SettingsDep, require_role, require_scope
from quorum.config import get_settings
from quorum.domain.approval import AUTOPILOT_SOURCE, auto_approve_due_at
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.domain.scopes import RUNS_READ, RUNS_WRITE
from quorum.infra.queue import enqueue_analysis_job
from quorum.infra.redis_client import get_redis
from quorum.infra.run_stream import run_stream as sse_run_stream
from quorum.services.analysis_helpers import trust_from_run_config
from quorum.services.analysis_service import AnalysisService

router = APIRouter(prefix="/analysis", tags=["analysis"])

_ALL_ROLES = (Role.VIEWER, Role.ANALYST, Role.MANAGER, Role.ADMIN)

# Reachable by Clerk users (by role) and by API keys holding the scope.
RunsReader = Annotated[OrgContext, Depends(require_scope(RUNS_READ))]
RunsReaderViewer = Annotated[OrgContext, Depends(require_scope(RUNS_READ, roles=_ALL_ROLES))]
RunsWriter = Annotated[
    OrgContext,
    Depends(require_scope(RUNS_WRITE, roles=(Role.ANALYST, Role.MANAGER, Role.ADMIN))),
]

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class CreateAnalysisRunRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=32)


class CreateAnalysisRunResponse(BaseModel):
    run_id: UUID


class ContradictionResponse(BaseModel):
    topic: str
    side_a: str
    side_b: str
    severity: str


class RunApprovalResponse(BaseModel):
    """How the PM decision was approved when no human did (QA D9)."""

    kind: str
    hours_waited: float | None = None
    window_hours: float | None = None
    approved_at: datetime | None = None


class AnalysisRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticker_symbol: str
    status: str
    mode: str
    conviction: float | None
    cost_usd: float | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None
    confidence_band: str | None = None
    aggregate_credibility: float | None = None
    contradictions: list[ContradictionResponse] = Field(default_factory=list)
    credibility_scores: dict[str, float] = Field(default_factory=dict)
    # Where stub evidence entered the run (see quorum.domain.data_quality).
    data_quality: dict[str, Any] = Field(default_factory=dict)
    # "api" | "watchlist_autopilot" | "track_record"; null for runs before migration 019.
    source: str | None = None
    review_requested_at: datetime | None = None
    # Autopilot runs still awaiting review: when the sweep will auto-approve it.
    auto_approve_at: datetime | None = None
    # Set when no human approved the decision; null for human-approved runs.
    approval: RunApprovalResponse | None = None


def _approval_fields(run) -> dict[str, Any]:
    source = getattr(run, "source", None)
    requested = getattr(run, "review_requested_at", None)
    raw = (run.config or {}).get("approval")
    due = None
    if source == AUTOPILOT_SOURCE and run.status == "awaiting_review":
        due = auto_approve_due_at(requested, get_settings().autopilot_auto_approve_hours)
    return {
        "source": source,
        "review_requested_at": requested,
        "auto_approve_at": due,
        "approval": RunApprovalResponse.model_validate(raw) if isinstance(raw, dict) else None,
    }


def _run_response(run) -> AnalysisRunResponse:
    trust = trust_from_run_config(run.config)
    contradictions = [
        ContradictionResponse.model_validate(row)
        for row in trust.get("contradictions") or []
        if isinstance(row, dict)
    ]
    scores = trust.get("credibility_scores") or {}
    return AnalysisRunResponse(
        id=run.id,
        ticker_symbol=run.ticker_symbol,
        status=run.status,
        mode=run.mode,
        conviction=run.conviction,
        cost_usd=float(run.cost_usd) if run.cost_usd is not None else None,
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
        confidence_band=trust.get("confidence_band"),
        aggregate_credibility=trust.get("aggregate_credibility"),
        contradictions=contradictions,
        credibility_scores={
            str(key): float(value)
            for key, value in scores.items()
            if isinstance(value, (int, float))
        },
        data_quality=dict(run.data_quality or {}),
        **_approval_fields(run),
    )


class AnalysisRunListResponse(BaseModel):
    items: list[AnalysisRunResponse]
    # Rows the page is drawn from: failed runs excluded when include_failed=false.
    total: int
    limit: int
    offset: int
    # Every run row in the org by status, whatever the filter (QA D5, D12).
    status_counts: dict[str, int] = Field(default_factory=dict)


class RunTimelineEventResponse(BaseModel):
    id: str | None = None
    type: str
    agent: str | None = None
    step_order: int | None = None
    status: str | None = None
    # When the step finished, ISO 8601 UTC (QA D6). None for non-step events.
    completed_at: datetime | None = None
    conviction: float | None = None
    error: str | None = None
    transcript: str | None = None
    round: int | None = None
    run_id: str | None = None
    pending_nodes: list[str] | None = None


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent: str
    text: str
    stance: str
    confidence: float
    evidence_ids: list[UUID]
    # The ref is a sanitizer placeholder, not a citation the model made.
    evidence_fallback: bool = False


def _get_analysis_service() -> AnalysisService:
    return AnalysisService()


@router.post(
    "/runs",
    response_model=CreateAnalysisRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_analysis_run(
    body: CreateAnalysisRunRequest,
    org: RunsWriter,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> CreateAnalysisRunResponse:
    run_id, _status = await service.create_run(
        db,
        org.org_id,
        body.ticker,
        actor_user_id=org.user_id,
    )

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


@router.get("/runs", response_model=AnalysisRunListResponse)
async def list_analysis_runs(
    org: RunsReaderViewer,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    include_failed: bool = Query(default=True),
) -> AnalysisRunListResponse:
    result = await service.list_runs(
        db, org.org_id, limit=limit, offset=offset, include_failed=include_failed
    )
    return AnalysisRunListResponse(
        items=[_run_response(run) for run in result["items"]],
        total=result["total"],
        limit=result["limit"],
        offset=result["offset"],
        status_counts=result["status_counts"],
    )


@router.get("/runs/{run_id}", response_model=AnalysisRunResponse)
async def get_analysis_run(
    run_id: UUID,
    org: RunsReader,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> AnalysisRunResponse:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")
    return _run_response(run)


# A completed or failed run's claims and timeline never change again (QA D8). Let the
# browser reuse them briefly: private (never a shared cache) and varying on the bearer
# token, so a different user or org never gets another's copy.
TERMINAL_CACHE_CONTROL = "private, max-age=300"
TERMINAL_RUN_STATUSES = frozenset({"completed", "failed"})


def _cache_if_terminal(response: Response, run_status: str | None) -> None:
    if run_status in TERMINAL_RUN_STATUSES:
        response.headers["Cache-Control"] = TERMINAL_CACHE_CONTROL
        response.headers["Vary"] = "Authorization"


@router.get("/runs/{run_id}/claims", response_model=list[ClaimResponse])
async def list_analysis_run_claims(
    run_id: UUID,
    org: RunsReader,
    db: DbSession,
    response: Response,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> list[ClaimResponse]:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")
    _cache_if_terminal(response, run.status)

    claims = await service.list_claims(db, org.org_id, run_id)
    evidence_map = await service.evidence_ids_by_claim(
        db, [claim.id for claim in claims], org_id=org.org_id
    )
    return [
        ClaimResponse(
            id=claim.id,
            agent=claim.agent,
            text=claim.text,
            stance=claim.stance,
            confidence=claim.confidence,
            evidence_ids=evidence_map.get(claim.id, []),
            evidence_fallback=claim.evidence_fallback,
        )
        for claim in claims
    ]


@router.get("/runs/{run_id}/timeline", response_model=list[RunTimelineEventResponse])
async def get_analysis_run_timeline(
    run_id: UUID,
    org: RunsReaderViewer,
    db: DbSession,
    response: Response,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> list[RunTimelineEventResponse]:
    events = await service.get_run_timeline(db, org.org_id, run_id)
    if events is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")
    terminal = {"run_complete": "completed", "run_failed": "failed"}
    _cache_if_terminal(
        response, next((terminal[e["type"]] for e in events if e["type"] in terminal), None)
    )
    return [RunTimelineEventResponse.model_validate(event) for event in events]


@router.get("/runs/{run_id}/stream")
async def stream_analysis_run(
    run_id: UUID,
    org: RunsReader,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> StreamingResponse:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")

    # The stream reads only Redis and can last for minutes. End the request's
    # transaction now: otherwise its connection sits idle-in-transaction for the
    # whole stream (pinning Neon compute), and get_db's teardown commit fails on a
    # connection the server has since dropped.
    await db.commit()

    return StreamingResponse(
        sse_run_stream(get_redis(settings), str(run_id)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


class ClaimPreviewResponse(BaseModel):
    agent: str
    text: str
    stance: str
    confidence: float
    evidence_ids: list[str]


class InterruptStateResponse(BaseModel):
    run_id: UUID
    status: str
    pending_nodes: list[str]
    awaiting_review: bool
    ticker: str
    trade_date: str | None = None
    draft_decision: dict | None = None
    risk_assessment: str | None = None
    bull_thesis: str | None = None
    bear_thesis: str | None = None
    claims_preview: list[ClaimPreviewResponse] = Field(default_factory=list)
    claim_count: int = 0


class ResumeRunRequest(BaseModel):
    action: str = Field(min_length=1)
    conviction: float = Field(ge=0.0, le=1.0)
    thesis_override: str | None = None
    notes: str | None = None


@router.get("/runs/{run_id}/interrupt", response_model=InterruptStateResponse)
async def get_analysis_run_interrupt(
    run_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> InterruptStateResponse:
    run = await service.get_run(db, org.org_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")

    interrupt_state = await service.get_interrupt_state(db, org.org_id, run_id)
    if interrupt_state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found")

    return InterruptStateResponse(
        run_id=run_id,
        status=interrupt_state.status,
        pending_nodes=interrupt_state.pending_nodes,
        awaiting_review=interrupt_state.status == "awaiting_review",
        ticker=interrupt_state.ticker,
        trade_date=interrupt_state.trade_date,
        draft_decision=interrupt_state.draft_decision,
        risk_assessment=interrupt_state.risk_assessment,
        bull_thesis=interrupt_state.bull_thesis,
        bear_thesis=interrupt_state.bear_thesis,
        claims_preview=[
            ClaimPreviewResponse.model_validate(claim) for claim in interrupt_state.claims_preview
        ],
        claim_count=interrupt_state.claim_count,
    )


@router.post("/runs/{run_id}/resume", response_model=AnalysisRunResponse)
async def resume_analysis_run(
    run_id: UUID,
    body: ResumeRunRequest,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> AnalysisRunResponse:
    try:
        run = await service.resume_run(
            db,
            org.org_id,
            run_id,
            action=body.action,
            conviction=body.conviction,
            thesis_override=body.thesis_override,
            notes=body.notes,
            actor_user_id=org.user_id,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return _run_response(run)


@router.post(
    "/runs/{run_id}/retry",
    response_model=CreateAnalysisRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_analysis_run(
    run_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    settings: SettingsDep,
    service: Annotated[AnalysisService, Depends(_get_analysis_service)],
) -> CreateAnalysisRunResponse:
    try:
        run = await service.prepare_run_retry(db, org.org_id, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    try:
        await enqueue_analysis_job(
            settings,
            run_id=run.id,
            org_id=org.org_id,
            ticker=run.ticker_symbol,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis queue unavailable",
        ) from exc

    return CreateAnalysisRunResponse(run_id=run.id)
