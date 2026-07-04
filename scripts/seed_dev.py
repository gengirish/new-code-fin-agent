#!/usr/bin/env python3
"""Idempotent dev database seed — CLI only, never exposed over HTTP."""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select

from quorum.config import get_settings
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import dispose_engine, get_session_factory, set_org_context

DEMO_ORG_SLUG = "demo"
DEMO_ORG_NAME = "Demo Investment Firm"
DEMO_ADMIN_EMAIL = "admin@demo.quorum.local"
DEMO_ADMIN_NAME = "Demo Admin"


async def seed(*, dry_run: bool = False) -> None:
    settings = get_settings()
    factory = get_session_factory(settings)

    async with factory() as session:
        org_result = await session.execute(
            select(Organization).where(Organization.slug == DEMO_ORG_SLUG)
        )
        org = org_result.scalar_one_or_none()
        if org is None:
            org = Organization(name=DEMO_ORG_NAME, slug=DEMO_ORG_SLUG)
            session.add(org)
            await session.flush()
            print(f"Created organization: {org.name} ({org.slug})")
        else:
            print(f"Organization already exists: {org.name} ({org.slug})")

        user_result = await session.execute(select(User).where(User.email == DEMO_ADMIN_EMAIL))
        user = user_result.scalar_one_or_none()
        if user is None:
            user = User(
                email=DEMO_ADMIN_EMAIL,
                full_name=DEMO_ADMIN_NAME,
                clerk_user_id="dev_demo_admin",
            )
            session.add(user)
            await session.flush()
            print(f"Created user: {user.email}")
        else:
            print(f"User already exists: {user.email}")

        await set_org_context(session, org.id)
        membership_result = await session.execute(
            select(Membership).where(
                Membership.org_id == org.id,
                Membership.user_id == user.id,
            )
        )
        membership = membership_result.scalar_one_or_none()
        if membership is None:
            session.add(Membership(org_id=org.id, user_id=user.id, role=Role.ADMIN))
            print(f"Created admin membership for {user.email} in {org.slug}")
        else:
            if membership.role != Role.ADMIN:
                membership.role = Role.ADMIN
                print(f"Updated membership role to admin for {user.email}")
            else:
                print(f"Admin membership already exists for {user.email}")

        if dry_run:
            await session.rollback()
            print("Dry run — no changes committed.")
        else:
            await session.commit()
            print("Seed complete.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Quorum dev database (idempotent CLI).")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run seed logic but roll back instead of committing.",
    )
    args = parser.parse_args()

    if not get_settings().database_url:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    try:
        asyncio.run(seed(dry_run=args.dry_run))
    finally:
        asyncio.run(dispose_engine())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
