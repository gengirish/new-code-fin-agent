"""Redis stream helpers for War Room SSE fan-out."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis


def _serialize_field(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return json.dumps(value, default=str)


async def publish_run_event(
    client: redis.Redis,
    run_id: str,
    event: dict[str, Any],
    *,
    maxlen: int = 10_000,
) -> str:
    """Append an analysis run event to ``run:{id}:events`` via XADD."""
    stream_key = f"run:{run_id}:events"
    fields = {key: _serialize_field(val) for key, val in event.items()}
    if "type" not in fields:
        fields["type"] = "agent_event"
    entry_id: str = await client.xadd(stream_key, fields, maxlen=maxlen, approximate=True)
    return entry_id
