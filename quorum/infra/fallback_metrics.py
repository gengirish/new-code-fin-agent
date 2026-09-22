"""Rolling 24h count of degraded runs, kept in Redis hourly buckets.

Read by ``/health`` without touching tenant tables (those are RLS-scoped per org).
Best effort: a Redis failure never affects the run that is being counted.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import redis.asyncio as redis

logger = logging.getLogger(__name__)

_KEY_PREFIX = "quorum:degraded_runs"
_WINDOW_HOURS = 24
_BUCKET_TTL_SECONDS = (_WINDOW_HOURS + 1) * 3600


def _bucket_key(moment: datetime) -> str:
    return f"{_KEY_PREFIX}:{moment.astimezone(UTC):%Y%m%d%H}"


async def record_degraded_run(client: redis.Redis | None, *, now: datetime | None = None) -> None:
    if client is None:
        return
    key = _bucket_key(now or datetime.now(UTC))
    try:
        await client.incr(key)
        await client.expire(key, _BUCKET_TTL_SECONDS)
    except Exception:
        logger.debug("degraded run counter update failed key=%s", key)


async def count_degraded_runs_24h(
    client: redis.Redis | None, *, now: datetime | None = None
) -> int | None:
    """Degraded runs in the last 24 hourly buckets; ``None`` when Redis is unavailable."""
    if client is None:
        return None
    current = now or datetime.now(UTC)
    keys = [_bucket_key(current - timedelta(hours=h)) for h in range(_WINDOW_HOURS)]
    try:
        values = await client.mget(keys)
    except Exception:
        logger.debug("degraded run counter read failed")
        return None
    return sum(int(v) for v in values if v is not None)
