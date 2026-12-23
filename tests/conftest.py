"""Shared pytest fixtures for Quorum API tests."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from quorum.agents.graph_runtime import shutdown_analysis_graph_runtime
from quorum.config import get_settings
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import dispose_engine, get_session_factory, set_org_context
from quorum.main import create_app
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_REPO_ROOT = Path(__file__).resolve().parents[1]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "integration: integration tests requiring PostgreSQL (DATABASE_URL)",
    )
    config.addinivalue_line(
        "markers",
        "unit: unit tests with mocked dependencies (no database required)",
    )


def _database_url() -> str | None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        url = "postgresql+asyncpg://" + url.removeprefix("postgresql://")
    return url


async def _can_connect(url: str) -> bool:
    from sqlalchemy.ext.asyncio import create_async_engine

    connect_args = {"ssl": True} if "neon.tech" in url else {}
    engine = create_async_engine(url, pool_pre_ping=True, connect_args=connect_args)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        await engine.dispose()


def make_dev_token(
    org_id: UUID | str,
    role: str,
    email: str,
    *,
    user_id: UUID | str | None = None,
) -> str:
    """Build a dev-bypass bearer token matching ``AuthService._authenticate_dev_bypass``."""
    payload = {
        "sub": str(user_id or uuid4()),
        "org_id": str(org_id),
        "role": role,
        "email": email,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    return raw.rstrip("=")


def dev_auth_header(
    org_id: UUID | str,
    role: str,
    email: str,
    *,
    user_id: UUID | str | None = None,
) -> dict[str, str]:
    token = make_dev_token(org_id, role, email, user_id=user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def postgres_url() -> str | None:
    url = _database_url()
    if url is None:
        return None
    if not asyncio.run(_can_connect(url)):
        return None
    return url


@pytest.fixture(scope="session")
def require_postgres(postgres_url: str | None) -> str:
    if postgres_url is None:
        pytest.skip("PostgreSQL unavailable (set DATABASE_URL and ensure server is running)")
    return postgres_url


@pytest.fixture(scope="session")
def migrated_db(require_postgres: str) -> str:
    env = os.environ.copy()
    env["DATABASE_URL"] = require_postgres
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        env=env,
        cwd=_REPO_ROOT,
    )
    return require_postgres


@pytest.fixture(autouse=True)
def _dev_auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "development")
    # Real keys in a local .env would send every test app's traces to that Langfuse
    # project. Empty values beat .env and keep tracing off; tests that exercise
    # tracing build their own client.
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def ingestion_stub_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Enable deterministic ingestion stub mode for Phase 2 tests."""
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def analysis_stub_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Enable deterministic LLM stub mode for Phase 3 analysis tests."""
    monkeypatch.setenv("QUORUM_LLM_STUB", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest_asyncio.fixture
async def async_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def session_factory(migrated_db: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    os.environ["DATABASE_URL"] = migrated_db
    get_settings.cache_clear()
    await dispose_engine()
    settings = get_settings()
    factory = get_session_factory(settings)
    try:
        yield factory
    finally:
        # The graph singleton's checkpointer pool and lock belong to this test's
        # event loop; a later test reusing them fails with "different event loop".
        await shutdown_analysis_graph_runtime()
        await dispose_engine()
        get_settings.cache_clear()


@pytest_asyncio.fixture
async def org_a(session_factory: async_sessionmaker[AsyncSession]) -> Organization:
    async with session_factory() as session:
        org = Organization(name="Org A", slug=f"test-org-a-{uuid4().hex[:12]}")
        session.add(org)
        await session.commit()
        await session.refresh(org)
        return org


@pytest_asyncio.fixture
async def org_b(session_factory: async_sessionmaker[AsyncSession]) -> Organization:
    async with session_factory() as session:
        org = Organization(name="Org B", slug=f"test-org-b-{uuid4().hex[:12]}")
        session.add(org)
        await session.commit()
        await session.refresh(org)
        return org


@pytest_asyncio.fixture
def user_a_clerk_sub() -> UUID:
    """Dev token ``sub`` claim — stored as ``users.clerk_user_id`` for lookup."""
    return uuid4()


@pytest_asyncio.fixture
async def user_a(
    session_factory: async_sessionmaker[AsyncSession],
    user_a_clerk_sub: UUID,
) -> User:
    async with session_factory() as session:
        user = User(
            email=f"admin-{uuid4().hex[:8]}@test.quorum",
            full_name="Admin User",
            clerk_user_id=str(user_a_clerk_sub),
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


@pytest_asyncio.fixture
async def membership_a(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
) -> Membership:
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        membership = Membership(org_id=org_a.id, user_id=user_a.id, role=Role.ADMIN)
        session.add(membership)
        await session.commit()
        await session.refresh(membership)
        return membership
