#!/usr/bin/env python3
"""Count database round trips per API endpoint, in-process (QA D8).

Locally every endpoint answers in milliseconds, so production's multi-second loads
come from the network between Fly and Neon, not from Python. Each statement is a
round trip, so  round trips x Fly<->Neon RTT  is roughly the latency floor a
request pays in production. Runs the app via ASGI against a LOCAL database only.

    DATABASE_URL=postgresql+asyncpg://quorum:quorum@127.0.0.1:55432/quorum \\
    REDIS_URL=redis://127.0.0.1:56379 APP_ENV=development \\
    python scripts/count_db_roundtrips.py --fixture fixture.json [--rtt-ms 60 200]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--rtt-ms", type=float, nargs="*", default=[2.0, 60.0, 220.0])
    args = ap.parse_args()
    url = os.environ.get("DATABASE_URL", "")
    if urlparse(url.replace("+asyncpg", "")).hostname not in LOCAL_HOSTS:
        sys.exit("refusing a non-local DATABASE_URL")

    import httpx
    from quorum.config import get_settings
    from quorum.infra.db import get_engine
    from quorum.main import create_app
    from sqlalchemy import event

    sys.path.insert(0, os.path.dirname(__file__))
    from measure_latency import endpoints

    with open(args.fixture) as fh:
        fx = json.load(fh)
    app = create_app()
    engine = get_engine(get_settings())
    count = {"n": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(*_a, **_k) -> None:
        count["n"] += 1

    headers = {"Authorization": f"Bearer {fx['token']}"}
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://t", headers=headers) as c,
    ):
        items = (await c.get("/api/v1/journal/decisions")).json()
        items = items.get("items", items) if isinstance(items, dict) else items
        first = items[0] if items else None
        decision_id = (first.get("id") or first.get("decision", {}).get("id")) if first else None

        rtts = args.rtt_ms
        print(
            "| Page | Endpoint | DB round trips | "
            + " | ".join(f"floor @ {r:g} ms RTT" for r in rtts)
            + " |"
        )
        print("|---|---|---|" + "---|" * len(rtts))
        for page, name, path in endpoints(fx, decision_id):
            await c.get(path)  # warm caches so the count is the steady state
            count["n"] = 0
            resp = await c.get(path)
            n = count["n"]
            floors = " | ".join(f"{n * r / 1000:.2f} s" for r in rtts)
            print(f"| {page} | {name} ({resp.status_code}) | {n} | {floors} |")


if __name__ == "__main__":
    asyncio.run(main())
