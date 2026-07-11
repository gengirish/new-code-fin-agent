import asyncio
from weakref import WeakKeyDictionary

import redis.asyncio as redis

from quorum.config import Settings

_redis_by_loop: WeakKeyDictionary[asyncio.AbstractEventLoop, redis.Redis] = WeakKeyDictionary()


def get_redis(settings: Settings) -> redis.Redis:
    """Return a Redis client bound to the current asyncio event loop."""
    loop = asyncio.get_running_loop()
    client = _redis_by_loop.get(loop)
    if client is None:
        client = redis.from_url(settings.redis_url, decode_responses=True)
        _redis_by_loop[loop] = client
    return client


async def close_redis() -> None:
    global _redis_by_loop
    for client in list(_redis_by_loop.values()):
        await client.aclose()
    _redis_by_loop = WeakKeyDictionary()


async def ping_redis(settings: Settings) -> bool:
    try:
        client = get_redis(settings)
        return (await client.ping()) is True
    except Exception:
        return False
