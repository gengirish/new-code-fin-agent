"""Internal endpoints for ops cron triggers — not for public clients."""

from typing import Annotated

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel

from quorum.api.deps import SettingsDep

router = APIRouter(prefix="/internal", tags=["internal"])


class CronEnqueueResponse(BaseModel):
    status: str
    job_id: str | None = None


@router.post("/cron/watchlist-autopilot", response_model=CronEnqueueResponse)
async def trigger_watchlist_autopilot(
    settings: SettingsDep,
    x_cron_secret: Annotated[str | None, Header()] = None,
) -> CronEnqueueResponse:
    """Enqueue nightly watchlist re-analysis across all active orgs."""
    if not settings.cron_secret or x_cron_secret != settings.cron_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing cron secret",
        )

    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await pool.enqueue_job("watchlist_autopilot_task")
    finally:
        await pool.aclose()

    return CronEnqueueResponse(
        status="enqueued",
        job_id=job.job_id if job is not None else None,
    )
