"""Process-local cache of HITL interrupt summaries (QA D8).

While a run is ``awaiting_review`` its LangGraph checkpoint is frozen: nothing
changes until a human resumes it. Every /interrupt call used to load and
deserialise the whole checkpoint again. The summary is cached per run and only
for that status, so a resumed run (status ``running``) can never be served a
stale summary; ``resume_run`` also drops the entry. The org check happens in the
service before the cache is consulted.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any

FROZEN_STATUS = "awaiting_review"
TTL_SECONDS = 15 * 60
MAX_ENTRIES = 256

_entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()


def get(run_id: str, status: str) -> Any | None:
    if status != FROZEN_STATUS:
        return None
    hit = _entries.get(run_id)
    if hit is None:
        return None
    expires, summary = hit
    if expires < time.monotonic():
        _entries.pop(run_id, None)
        return None
    _entries.move_to_end(run_id)
    return summary


def put(run_id: str, status: str, summary: Any) -> None:
    if status != FROZEN_STATUS:
        return
    _entries[run_id] = (time.monotonic() + TTL_SECONDS, summary)
    _entries.move_to_end(run_id)
    while len(_entries) > MAX_ENTRIES:
        _entries.popitem(last=False)


def invalidate(run_id: str) -> None:
    _entries.pop(run_id, None)


def clear() -> None:
    _entries.clear()
