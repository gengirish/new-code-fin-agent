"""Internal endpoints for ops cron triggers — not for public clients."""

from typing import Annotated

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel

from quorum.api.deps import SettingsDep
from quorum.config import Settings
from quorum.services.memory_service import MemoryService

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
