from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from quorum.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine(settings: Settings) -> AsyncEngine:
    global _engine
    if _engine is None:
        kwargs: dict[str, object] = {
            "echo": settings.debug,
            "connect_args": settings.database_connect_args,
        }
        if settings.database_is_serverless:
            # Serverless Postgres (Neon) bills by compute uptime and only suspends
            # once every client connection is closed. QueuePool never evicts idle
            # connections (pool_recycle only acts on checkout), so a single request
            # would pin the compute at 100% forever. NullPool closes on release.
            kwargs["poolclass"] = NullPool
        else:
            kwargs["pool_pre_ping"] = True
            kwargs["pool_recycle"] = 1800
        _engine = create_async_engine(settings.database_url, **kwargs)
    return _engine


def get_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(settings),
            expire_on_commit=False,
        )
    return _session_factory


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def set_org_context(session: AsyncSession, org_id: UUID) -> None:
    # SET/SET LOCAL do not accept bind parameters on Postgres; use set_config instead.
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": str(org_id)},
    )


async def get_db_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    factory = get_session_factory(settings)
    async with factory() as session:
        yield session


async def get_tenant_session(org_id: UUID) -> AsyncIterator[AsyncSession]:
    settings = get_settings()
    factory = get_session_factory(settings)
    async with factory() as session:
        await set_org_context(session, org_id)
        yield session
