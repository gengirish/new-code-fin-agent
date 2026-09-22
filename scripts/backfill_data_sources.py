#!/usr/bin/env python3
"""Label pre-migration-010 outcomes and lessons with their data source (per org).

Dry run by default: prints what each org's rows would be labeled. Pass --apply to write.
Runs per org under RLS context, which the migration itself cannot do reliably.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from quorum.config import get_settings
from quorum.infra.db import dispose_engine, get_session_factory
from quorum.services.data_source_backfill import DataSourceBackfillService


async def run(*, apply: bool) -> None:
    factory = get_session_factory(get_settings())
    service = DataSourceBackfillService()
    async with factory() as session:
        org_ids = await service.list_org_ids(session)

    totals: dict[str, int] = {}
    for org_id in org_ids:
        async with factory() as session:
            counts = await service.backfill_org(session, org_id, apply=apply)
            if apply:
                await session.commit()
            else:
                await session.rollback()
        if any(counts.values()):
            print(f"org {org_id}: {counts}")
        for key, value in counts.items():
            totals[key] = totals.get(key, 0) + value

    mode = "applied" if apply else "dry run (no changes written)"
    print(f"{len(org_ids)} orgs — {mode}: {totals}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="Write labels (default: dry run).")
    args = parser.parse_args()

    if not get_settings().database_url:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1
    try:
        asyncio.run(run(apply=args.apply))
    finally:
        asyncio.run(dispose_engine())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
