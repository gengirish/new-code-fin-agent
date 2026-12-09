"""Internal endpoints for ops cron triggers — not for public clients."""

from typing import Annotated
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel

from quorum.api.deps import DbSession, SettingsDep
from quorum.config import Settings
from quorum.domain.errors import NotFoundError
from quorum.services.memory_service import MemoryService
from quorum.services.track_record_scoring import TrackRecordScoringService
from quorum.services.track_record_service import TrackRecordService

router = APIRouter(prefix="/internal", tags=["internal"])


class CronEnqueueResponse(BaseModel):
    status: str
    job_id: str | None = None
    enqueued: int | None = None


def _validate_cron_secret(settings: Settings, x_cron_secret: str | None) -> None:
    if not settings.cron_secret or x_cron_secret != settings.cron_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing cron secret",
        )


@router.post("/cron/watchlist-autopilot", response_model=CronEnqueueResponse)
async def trigger_watchlist_autopilot(
    settings: SettingsDep,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> CronEnqueueResponse:
    """Enqueue nightly watchlist re-analysis across all active orgs."""
    _validate_cron_secret(settings, x_cron_secret)

    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await pool.enqueue_job("watchlist_autopilot_task")
    finally:
        await pool.aclose()

    return CronEnqueueResponse(
        status="enqueued",
        job_id=job.job_id if job is not None else None,
    )


@router.post("/cron/measure-outcomes", response_model=CronEnqueueResponse)
async def trigger_measure_outcomes(
    settings: SettingsDep,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> CronEnqueueResponse:
    """Enqueue outcome measurement for all decisions past a due horizon."""
    _validate_cron_secret(settings, x_cron_secret)

    service = MemoryService(settings=settings)
    result = await service.enqueue_due_outcome_measurements()

    return CronEnqueueResponse(
        status="enqueued",
        enqueued=result["enqueued"],
    )


@router.post("/cron/track-record-weekly", response_model=CronEnqueueResponse)
async def trigger_track_record_weekly(
    settings: SettingsDep,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> CronEnqueueResponse:
    """Enqueue this week's forward track-record slice (live mode only; skips otherwise)."""
    _validate_cron_secret(settings, x_cron_secret)
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await pool.enqueue_job("track_record_weekly_task")
    finally:
        await pool.aclose()
    return CronEnqueueResponse(status="enqueued", job_id=job.job_id if job is not None else None)


def _track_record_org(settings: Settings) -> UUID:
    org_id = TrackRecordService(settings=settings).org_id()
    if org_id is None:
        raise NotFoundError("Track record is not configured (TRACK_RECORD_ORG_ID)")
    return org_id


@router.get("/track-record/snapshot")
async def get_track_record_snapshot(
    settings: SettingsDep,
    db: DbSession,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> dict:
    """Latest nightly scoring snapshot, with its data date and sample size.

    Internal only (cron secret). There is no public track-record page until the plan's
    4.6 go/no-go gate is passed.
    """
    _validate_cron_secret(settings, x_cron_secret)
    result = await TrackRecordScoringService().latest(db, _track_record_org(settings))
    if result is None:
        raise NotFoundError("No track-record snapshot has been computed yet")
    return result


@router.get("/track-record/verify")
async def verify_track_record(
    settings: SettingsDep,
    db: DbSession,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> dict:
    """Recompute the hash chain and batch digests from the stored rows."""
    _validate_cron_secret(settings, x_cron_secret)
    return await TrackRecordService(settings=settings).verify(db, _track_record_org(settings))
