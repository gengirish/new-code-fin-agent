"""Redis JSON cache for ingestion fetch results."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

import redis.asyncio as redis

from quorum.config import Settings, get_settings
from quorum.infra.redis_client import get_redis
from quorum.ingestion.base import SourceResult


class RedisCache:
    """Cache ingestion payloads keyed by ``source:ticker:date`` with TTL."""

    def __init__(
        self,
        client: redis.Redis,
        *,
        ttl_seconds: int = 3600,
        key_prefix: str = "ingestion",
    ) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds
        self._key_prefix = key_prefix

    @staticmethod
    def cache_date(value: date | datetime | None = None) -> str:
        """ISO date string used in cache keys (defaults to UTC today)."""
        if isinstance(value, datetime):
            return value.astimezone(UTC).strftime("%Y-%m-%d")
        if isinstance(value, date):
            return value.isoformat()
        return datetime.now(UTC).strftime("%Y-%m-%d")

    def make_key(self, source: str, ticker: str, cache_date: str) -> str:
        return f"{self._key_prefix}:{source}:{ticker.upper()}:{cache_date}"

    async def get(self, source: str, ticker: str, cache_date: str) -> dict[str, Any] | None:
        raw = await self._client.get(self.make_key(source, ticker, cache_date))
        if raw is None:
            return None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    async def set(
        self,
        source: str,
        ticker: str,
        cache_date: str,
        payload: dict[str, Any],
    ) -> None:
        key = self.make_key(source, ticker, cache_date)
        await self._client.set(key, json.dumps(payload), ex=self._ttl_seconds)

    async def delete(self, source: str, ticker: str, cache_date: str) -> None:
        await self._client.delete(self.make_key(source, ticker, cache_date))


def _date_key(since: datetime | None = None, as_of: date | datetime | None = None) -> str:
    """Cache-key date segment.

    A live run keys on the ``since``/today date exactly as before. A past-dated run
    appends its as-of date, so it can never be served a live run's cached payload
    (or vice versa) — that would leak post-as-of content into a backtest.
    """
    base = RedisCache.cache_date(since)
    if as_of is None:
        return base
    return f"{base}:asof-{RedisCache.cache_date(as_of)}"


async def get_cached(
    source: str,
    ticker: str,
    *,
    since: datetime | None = None,
    as_of: date | datetime | None = None,
    settings: Settings | None = None,
) -> SourceResult | None:
    """Module-level helper used by the resilient orchestrator."""
    settings = settings or get_settings()
    cache = RedisCache(get_redis(settings))
    payload = await cache.get(source, ticker, _date_key(since, as_of))
    if payload is None:
        return None
    return SourceResult.model_validate(payload)


async def set_cached(
    source: str,
    ticker: str,
    result: SourceResult,
    *,
    since: datetime | None = None,
    as_of: date | datetime | None = None,
    ttl_seconds: int = 3600,
    settings: Settings | None = None,
) -> None:
    """Module-level helper used by the resilient orchestrator."""
    settings = settings or get_settings()
    cache = RedisCache(get_redis(settings), ttl_seconds=ttl_seconds)
    await cache.set(
        source,
        ticker,
        _date_key(since, as_of),
        result.model_dump(mode="json"),
    )
