"""Redis-backed token bucket rate limiter for ingestion sources."""

from __future__ import annotations

import time
from uuid import UUID

import redis.asyncio as redis

from quorum.config import Settings, get_settings
from quorum.infra.redis_client import get_redis

_TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local capacity = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])

local data = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(data[1])
local last_refill = tonumber(data[2])

if tokens == nil then
  tokens = capacity
  last_refill = now
else
  local elapsed = math.max(0, now - last_refill)
  tokens = math.min(capacity, tokens + (elapsed * rate))
  last_refill = now
end

local allowed = 0
if tokens >= requested then
  tokens = tokens - requested
  allowed = 1
end

redis.call('HMSET', key, 'tokens', tokens, 'last_refill', last_refill)
redis.call('EXPIRE', key, ttl)
return allowed
"""


class TokenBucketRateLimiter:
    """Simple per-bucket token bucket stored in Redis."""

    def __init__(
        self,
        client: redis.Redis,
        *,
        key_prefix: str = "ratelimit",
        default_rate: float = 1.0,
        default_capacity: int = 10,
        key_ttl_seconds: int = 120,
    ) -> None:
        self._client = client
        self._key_prefix = key_prefix
        self._default_rate = default_rate
        self._default_capacity = default_capacity
        self._key_ttl_seconds = key_ttl_seconds
        self._script = self._client.register_script(_TOKEN_BUCKET_LUA)

    def _bucket_key(self, bucket: str) -> str:
        return f"{self._key_prefix}:{bucket}"

    async def acquire(
        self,
        bucket: str,
        *,
        tokens: int = 1,
        rate: float | None = None,
        capacity: int | None = None,
    ) -> bool:
        """Try to consume ``tokens`` from the bucket. Returns True if allowed."""
        if tokens <= 0:
            return True
        allowed = await self._script(
            keys=[self._bucket_key(bucket)],
            args=[
                time.time(),
                rate if rate is not None else self._default_rate,
                capacity if capacity is not None else self._default_capacity,
                tokens,
                self._key_ttl_seconds,
            ],
        )
        return bool(allowed)

    async def wait_for_token(
        self,
        bucket: str,
        *,
        tokens: int = 1,
        rate: float | None = None,
        capacity: int | None = None,
        max_wait_seconds: float = 30.0,
        poll_interval_seconds: float = 0.25,
    ) -> bool:
        """Poll until a token is available or ``max_wait_seconds`` elapses."""
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            if await self.acquire(bucket, tokens=tokens, rate=rate, capacity=capacity):
                return True
            await _sleep(poll_interval_seconds)
        return False


async def acquire(
    source: str,
    *,
    limit: int = 30,
    window_seconds: int = 60,
    org_id: UUID | None = None,
    settings: Settings | None = None,
) -> bool:
    """Module-level helper used by the resilient orchestrator.

    With ``org_id`` the bucket is per-org (``org-<id>:<source>``) so one org's
    traffic against its own vendor quota cannot starve another's.
    """
    settings = settings or get_settings()
    limiter = TokenBucketRateLimiter(
        get_redis(settings),
        key_prefix="ingest:ratelimit",
        default_rate=limit / window_seconds,
        default_capacity=limit,
        key_ttl_seconds=window_seconds,
    )
    return await limiter.acquire(source if org_id is None else f"org-{org_id}:{source}")


async def _sleep(seconds: float) -> None:
    import asyncio

    await asyncio.sleep(seconds)
