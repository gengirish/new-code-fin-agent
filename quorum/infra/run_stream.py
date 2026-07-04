"""Redis stream reader for analysis run SSE fan-out."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import redis.asyncio as redis

_RUN_STREAM_KEY = "run:{run_id}:events"
_TERMINAL_EVENT_TYPES = frozenset({"run_complete", "run_failed"})


def run_events_stream_key(run_id: str) -> str:
    return _RUN_STREAM_KEY.format(run_id=run_id)


def _parse_field_value(raw: str) -> Any:
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw


async def read_run_events(
    client: redis.Redis,
    run_id: str,
    last_id: str = "0-0",
    *,
    block_ms: int = 5000,
    count: int = 50,
) -> AsyncIterator[dict[str, Any]]:
    """Yield decoded run events from Redis; stops after terminal run status events."""
    stream_key = run_events_stream_key(run_id)
    cursor = last_id

    while True:
        result = await client.xread({stream_key: cursor}, block=block_ms, count=count)
        if not result:
            continue

        for _stream_name, entries in result:
            for entry_id, fields in entries:
                cursor = entry_id
                event: dict[str, Any] = {"id": entry_id}
                for key, value in fields.items():
                    event[key] = _parse_field_value(value)
                yield event
                if event.get("type") in _TERMINAL_EVENT_TYPES:
                    return


async def run_stream(
    client: redis.Redis,
    run_id: str,
    last_id: str = "0-0",
    *,
    block_ms: int = 5000,
) -> AsyncIterator[str]:
    """Yield SSE-formatted lines from ``run:{id}:events``."""
    async for event in read_run_events(client, run_id, last_id, block_ms=block_ms):
        yield f"data: {json.dumps(event, default=str)}\n\n"
