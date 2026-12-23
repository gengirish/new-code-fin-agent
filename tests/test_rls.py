"""Row-level security integration tests for tenant isolation."""

from __future__ import annotations

import hashlib
from uuid import uuid4

import pytest
from quorum.domain.models import ApiKey, Organization
from quorum.infra.db import set_org_context
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.integration

# The role the app connects as in production (migration 020): no BYPASSRLS.
_APP_ROLE = "quorum_app"


async def _read_as_ordinary_role(session: AsyncSession) -> None:
    """Read as ``quorum_app`` for this transaction: superusers bypass RLS, even FORCE RLS.

    Local docker-compose connects as the bootstrap superuser; CI connects as
    ``quorum_app`` already, where this is a no-op.
    """
    await session.execute(text(f"SET LOCAL ROLE {_APP_ROLE}"))


@pytest.mark.asyncio
async def test_set_org_context_uses_set_config_with_bind_params(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Regression: SET LOCAL with bind params fails on asyncpg (syntax error at $1)."""
    org_id = uuid4()
    async with session_factory() as session:
        await set_org_context(session, org_id)
        result = await session.execute(
            text("SELECT current_setting('app.current_org_id', true)"),
        )
        assert result.scalar_one() == str(org_id)


async def _insert_api_key(
    session_factory: async_sessionmaker[AsyncSession],
    org: Organization,
    *,
    label: str,
) -> ApiKey:
    async with session_factory() as session:
        await set_org_context(session, org.id)
        key = ApiKey(
            org_id=org.id,
            name=f"{label} key",
            key_prefix=f"qrm_{label[:8]}",
            key_hash=hashlib.sha256(f"{label}-secret".encode()).hexdigest(),
            scopes=["read"],
        )
        session.add(key)
        await session.commit()
        await session.refresh(key)
        return key


@pytest.mark.asyncio
async def test_org_a_context_sees_only_org_a_api_keys(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
) -> None:
    key_a = await _insert_api_key(session_factory, org_a, label="org-a")
    await _insert_api_key(session_factory, org_b, label="org-b")

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await _read_as_ordinary_role(session)
        result = await session.execute(select(ApiKey))
        keys = list(result.scalars().all())

    assert len(keys) == 1
    assert keys[0].id == key_a.id
    assert keys[0].org_id == org_a.id


@pytest.mark.asyncio
async def test_org_b_cannot_see_org_a_api_keys(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
) -> None:
    key_a = await _insert_api_key(session_factory, org_a, label="org-a-hidden")
    await _insert_api_key(session_factory, org_b, label="org-b-visible")

    async with session_factory() as session:
        await set_org_context(session, org_b.id)
        await _read_as_ordinary_role(session)
        result = await session.execute(select(ApiKey))
        keys = list(result.scalars().all())

    key_ids = {key.id for key in keys}
    assert key_a.id not in key_ids
    assert all(key.org_id == org_b.id for key in keys)
