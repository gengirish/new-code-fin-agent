import redis.asyncio as redis

from quorum.config import Settings

_redis: redis.Redis | None = None


def get_redis(settings: Settings) -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
    _redis = None


async def ping_redis(settings: Settings) -> bool:
    try:
        client = get_redis(settings)
        return (await client.ping()) is True
    except Exception:
        return False
