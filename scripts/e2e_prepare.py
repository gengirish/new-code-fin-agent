#!/usr/bin/env python3
"""Seed deterministic E2E org/users and emit dev auth tokens — CLI only."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from quorum.config import get_settings
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import dispose_engine, get_session_factory, set_org_context

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND_ENV = _REPO_ROOT / "frontend" / ".env.e2e.local"

E2E_ORG_ID = UUID("e1111111-1111-4111-8111-111111111111")
E2E_ANALYST_SUB = UUID("e2222222-2222-4222-8222-222222222222")
E2E_VIEWER_SUB = UUID("e3333333-3333-4333-8333-333333333333")
E2E_ADMIN_SUB = UUID("e4444444-4444-4444-8444-444444444444")
E2E_ORG_SLUG = "e2e-org"
# example.com is reserved for documentation (RFC 2606) and is never routable.
# Do NOT use a `.local`/`.test`/`.invalid` TLD here: those are RFC 6761
# special-use names, and email-validator rejects them, so any endpoint that
# validates a recipient address fails on the fixture rather than on its own logic.
E2E_ANALYST_EMAIL = "analyst@e2e.example.com"
E2E_VIEWER_EMAIL = "viewer@e2e.example.com"
E2E_ADMIN_EMAIL = "admin@e2e.example.com"


def make_dev_token(
    org_id: UUID,
    sub: UUID,
    role: str,
    email: str,
) -> str:
    payload = {
        "sub": str(sub),
        "org_id": str(org_id),
        "role": role,
        "email": email,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    return raw.rstrip("=")


async def seed() -> dict[str, str]:
    settings = get_settings()
    factory = get_session_factory(settings)

    async with factory() as session:
        org_result = await session.execute(
            select(Organization).where(Organization.slug == E2E_ORG_SLUG)
        )
        org = org_result.scalar_one_or_none()
        if org is None:
            org = Organization(id=E2E_ORG_ID, name="E2E Test Org", slug=E2E_ORG_SLUG)
            session.add(org)
            await session.flush()
            print(f"Created organization: {org.slug} ({org.id})")
        else:
            print(f"Organization already exists: {org.slug} ({org.id})")

        await set_org_context(session, org.id)

        analyst = await _upsert_user(
            session,
            clerk_user_id=str(E2E_ANALYST_SUB),
            email=E2E_ANALYST_EMAIL,
            full_name="E2E Analyst",
        )
        viewer = await _upsert_user(
            session,
            clerk_user_id=str(E2E_VIEWER_SUB),
            email=E2E_VIEWER_EMAIL,
            full_name="E2E Viewer",
        )
        admin = await _upsert_user(
            session,
            clerk_user_id=str(E2E_ADMIN_SUB),
            email=E2E_ADMIN_EMAIL,
            full_name="E2E Admin",
        )
        await _upsert_membership(session, org.id, analyst.id, Role.ANALYST)
        await _upsert_membership(session, org.id, viewer.id, Role.VIEWER)
        await _upsert_membership(session, org.id, admin.id, Role.ADMIN)

        await session.commit()

    tokens = {
        "analyst": make_dev_token(org.id, E2E_ANALYST_SUB, Role.ANALYST, E2E_ANALYST_EMAIL),
        "viewer": make_dev_token(org.id, E2E_VIEWER_SUB, Role.VIEWER, E2E_VIEWER_EMAIL),
        "admin": make_dev_token(org.id, E2E_ADMIN_SUB, Role.ADMIN, E2E_ADMIN_EMAIL),
    }
    print(f"E2E org_id={org.id}")
    return tokens


async def _upsert_user(
    session,
    *,
    clerk_user_id: str,
    email: str,
    full_name: str,
) -> User:
    result = await session.execute(select(User).where(User.clerk_user_id == clerk_user_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(email=email, full_name=full_name, clerk_user_id=clerk_user_id)
        session.add(user)
        await session.flush()
        print(f"Created user: {email}")
    else:
        # Keep the fixture idempotent: the row is keyed on clerk_user_id, so a
        # changed seed email must be written through to the existing user.
        if user.email != email or user.full_name != full_name:
            user.email = email
            user.full_name = full_name
            print(f"Updated user: {email}")
        else:
            print(f"User already exists: {email}")
    return user


async def _upsert_membership(
    session,
    org_id: UUID,
    user_id: UUID,
    role: Role,
) -> None:
    result = await session.execute(
        select(Membership).where(
            Membership.org_id == org_id,
            Membership.user_id == user_id,
        )
    )
    membership = result.scalar_one_or_none()
    if membership is None:
        session.add(Membership(org_id=org_id, user_id=user_id, role=role))
        print(f"Created {role} membership for user {user_id}")
    elif membership.role != role:
        membership.role = role
        print(f"Updated membership role to {role} for user {user_id}")
    else:
        print(f"Membership already exists: {role} for user {user_id}")


def write_env_file(tokens: dict[str, str], api_url: str) -> Path:
    content = "\n".join(
        [
            "# Generated by scripts/e2e_prepare.py — do not commit",
            f"NEXT_PUBLIC_API_URL={api_url}",
            f"NEXT_PUBLIC_DEV_AUTH_TOKEN={tokens['analyst']}",
            f"E2E_DEV_AUTH_TOKEN={tokens['analyst']}",
            f"E2E_VIEWER_AUTH_TOKEN={tokens['viewer']}",
            f"E2E_ADMIN_AUTH_TOKEN={tokens['admin']}",
            "",
        ]
    )
    _FRONTEND_ENV.write_text(content, encoding="utf-8")
    print(f"Wrote {_FRONTEND_ENV}")
    return _FRONTEND_ENV


async def run(*, write_env: bool, token_role: str | None, api_url: str) -> int:
    tokens = await seed()
    await dispose_engine()
    get_settings.cache_clear()

    if write_env:
        write_env_file(tokens, api_url)

    if token_role:
        print(tokens[token_role])
        return 0

    print("E2E tokens ready (analyst + viewer + admin).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare E2E database seed and auth tokens")
    parser.add_argument(
        "--write-env",
        action="store_true",
        help="Write frontend/.env.e2e.local with API URL and analyst token",
    )
    parser.add_argument(
        "--token",
        choices=("analyst", "viewer", "admin"),
        help="Print a single token to stdout (for CI export)",
    )
    parser.add_argument(
        "--api-url",
        default="http://localhost:8000",
        help="API base URL written to env file (default: http://localhost:8000)",
    )
    args = parser.parse_args()

    try:
        return asyncio.run(
            run(write_env=args.write_env, token_role=args.token, api_url=args.api_url)
        )
    except Exception as exc:
        print(f"e2e_prepare failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
