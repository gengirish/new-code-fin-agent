from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, SessionTransaction
from sqlalchemy.pool import NullPool

from quorum.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

# SET/SET LOCAL do not accept bind parameters on Postgres; use set_config instead.
# The third argument makes it transaction-local, which is what RLS relies on.
_SET_ORG_SQL = text("SELECT set_config('app.current_org_id', :org_id, true)")
_ORG_CONTEXT_KEY = "quorum_org_id"
_SET_API_KEY_HASH_SQL = text("SELECT set_config('app.api_key_hash', :key_hash, true)")


class TenantSession(Session):
    """Sync session class behind every Quorum ``AsyncSession``.

    Exists for the ``after_begin`` hook below. The org context is transaction-local,
    so a commit ends it; this class makes every later transaction on the session
    re-acquire it, which is what lets long work commit between steps instead of
    holding one transaction (and one connection) open for its whole duration.
    """


@event.listens_for(TenantSession, "after_begin")
def _apply_org_context(
    session: Session,
    _transaction: SessionTransaction,
    connection: Connection,
) -> None:
    # Without this, any write after a mid-flow commit runs with no org context and
    # RLS's WITH CHECK rejects it wherever the app connects as ``quorum_app`` (migration
    # 020), the role that does not bypass RLS.
    # Sessions that never called set_org_context (cross-org cron queries) are untouched.
    org_id = session.info.get(_ORG_CONTEXT_KEY)
    if org_id is not None:
        connection.execute(_SET_ORG_SQL, {"org_id": org_id})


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
            # would pin the compute at 100% forever. NullPool closes on release —
            # which also means nothing may hold a transaction open across slow work:
            # there is no pre-ping to notice a connection the server has dropped.
            kwargs["poolclass"] = NullPool
        else:
            kwargs["pool_pre_ping"] = True
            kwargs["pool_recycle"] = 1800
        _engine = create_async_engine(settings.database_url, **kwargs)
    return _engine


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """The one way Quorum builds sessions: tenant-aware, attributes kept after commit."""
    return async_sessionmaker(
        engine,
        expire_on_commit=False,
        sync_session_class=TenantSession,
    )


def get_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = make_session_factory(get_engine(settings))
    return _session_factory


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def set_org_context(session: AsyncSession, org_id: UUID) -> None:
    """Scope ``session`` to ``org_id`` for this transaction and every later one."""
    session.info[_ORG_CONTEXT_KEY] = str(org_id)
    await session.execute(_SET_ORG_SQL, {"org_id": str(org_id)})


async def set_api_key_lookup(session: AsyncSession, key_hash: str) -> None:
    """Let this transaction read the one ``api_keys`` row with ``key_hash``.

    API-key auth must find its row before the org is known, and ``api_keys`` is under
    FORCE RLS. The ``api_key_lookup`` policy (migration 017) exposes exactly the row
    whose hash equals this setting, so only a caller holding the secret can use it.
    """
    await session.execute(_SET_API_KEY_HASH_SQL, {"key_hash": key_hash})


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
