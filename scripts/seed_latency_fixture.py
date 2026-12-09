#!/usr/bin/env python3
"""Seed a LOCAL database with what the latency measurement needs (QA D8).

Creates one org, then runs the stub analysis graph twice in-process: one run to
completion (decision + journal entry) and one stopped at the human-review
interrupt, so /interrupt has a real LangGraph checkpoint to read. Stub mode only:
no LLM or market-data calls, no credits spent.

Refuses any non-local DATABASE_URL. Prints the ids and a dev bearer token as JSON
for scripts/measure_latency.py.

    QUORUM_LLM_STUB=1 QUORUM_INGESTION_STUB=1 APP_ENV=development \\
    DATABASE_URL=postgresql+asyncpg://quorum:quorum@127.0.0.1:55432/quorum \\
    REDIS_URL=redis://127.0.0.1:56379 python scripts/seed_latency_fixture.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
from urllib.parse import urlparse
from uuid import uuid4

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _require_local(url: str) -> None:
    host = urlparse(url.replace("+asyncpg", "")).hostname
    if host not in LOCAL_HOSTS:
        sys.exit(f"refusing to seed non-local database host {host!r}")


def _dev_token(org_id: str, user_sub: str) -> str:
    payload = {"sub": user_sub, "org_id": org_id, "role": "admin", "email": "latency@local.test"}
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


async def main() -> None:
    url = os.environ.get("DATABASE_URL", "")
    _require_local(url)
    os.environ.setdefault("QUORUM_LLM_STUB", "1")
    os.environ.setdefault("QUORUM_INGESTION_STUB", "1")

    from quorum.config import get_settings
    from quorum.domain.models import AnalysisRun, Organization
    from quorum.infra.db import dispose_engine, get_session_factory, set_org_context
    from quorum.workers import tasks

    factory = get_session_factory(get_settings())
    async with factory() as session:
        org = Organization(name="Latency fixture", slug=f"latency-{uuid4().hex[:10]}")
        session.add(org)
        await session.flush()
        await set_org_context(session, org.id)
        done = AnalysisRun(
            org_id=org.id, ticker_symbol="MSFT", status="pending", prompt_version="v1"
        )
        held = AnalysisRun(
            org_id=org.id, ticker_symbol="AAPL", status="pending", prompt_version="v1"
        )
        session.add_all([done, held])
        await session.commit()
        org_id, done_id, held_id = str(org.id), str(done.id), str(held.id)

    await tasks.run_analysis_task({}, done_id, org_id, "MSFT")

    async def _no_resume(*_a, **_k) -> None:
        return None

    real = tasks._maybe_auto_resume_stub
    tasks._maybe_auto_resume_stub = _no_resume  # leave this run at the HITL interrupt
    try:
        await tasks.run_analysis_task({}, held_id, org_id, "AAPL")
    finally:
        tasks._maybe_auto_resume_stub = real

    await dispose_engine()
    print(
        json.dumps(
            {
                "org_id": org_id,
                "completed_run_id": done_id,
                "awaiting_run_id": held_id,
                "token": _dev_token(org_id, str(uuid4())),
            }
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
