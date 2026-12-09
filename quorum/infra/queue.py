"""Arq job dispatch. Long analysis work never runs in the request path."""

from __future__ import annotations

from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings

from quorum.config import Settings


async def enqueue_analysis_job(
    settings: Settings,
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
