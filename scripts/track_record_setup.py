#!/usr/bin/env python3
"""Create (or find) the internal organization that owns the forward track record.

CLI only, never an HTTP endpoint. Idempotent. Prints the UUID to put in
``TRACK_RECORD_ORG_ID`` (see docs/TRACK_RECORD.md). Uses DATABASE_URL.
"""

from __future__ import annotations

import asyncio

from quorum.config import get_settings
from quorum.domain.models import Organization
from quorum.infra.db import dispose_engine, get_session_factory
from sqlalchemy import select

ORG_SLUG = "quorum-track-record"
ORG_NAME = "Quorum Track Record (internal)"


async def main() -> None:
    factory = get_session_factory(get_settings())
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == ORG_SLUG))
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name=ORG_NAME, slug=ORG_SLUG)
            session.add(org)
            await session.flush()
            print(f"Created organization {ORG_NAME}")
        else:
            print(f"Organization already exists: {ORG_NAME}")
        await session.commit()
        print(f"TRACK_RECORD_ORG_ID={org.id}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
