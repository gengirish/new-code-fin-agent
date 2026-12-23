"""Singleton compiled analysis graph + LangGraph checkpointer (Postgres or Memory)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from quorum.agents.graph import compile_analysis_graph
from quorum.agents.state import CHECKPOINT_TYPES
from quorum.config import get_settings

logger = logging.getLogger(__name__)

_init_lock = asyncio.Lock()
_compiled_graph: Any = None
_pool: Any = None


def checkpoint_serializer() -> JsonPlusSerializer:
    """Checkpoint serializer that deserializes only the types our graph state holds.

    LangGraph's default lets any class named in a checkpoint be imported on load and
    warns ("Deserializing unregistered type ...") that a later release will block them.
    An explicit allowlist ends the warnings, keeps paused runs resumable after that
    change, and refuses any other class a tampered checkpoint might name.
    """
    return JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES)


def _memory_saver() -> MemorySaver:
    return MemorySaver(serde=checkpoint_serializer())


def _normalize_psycopg_conninfo(url: str) -> str:
    """Strip SQLAlchemy async driver prefix so psycopg can connect."""
    u = url.strip()
    if u.startswith("postgresql+asyncpg://"):
        u = "postgresql://" + u.removeprefix("postgresql+asyncpg://")
    if "neon.tech" in u and "sslmode=" not in u:
        sep = "&" if "?" in u else "?"
        u = f"{u}{sep}sslmode=require"
    return u


def get_runtime_compiled_graph() -> Any:
    """Return the app-wide compiled graph (must be initialized at startup)."""
    if _compiled_graph is None:
        msg = (
            "Analysis LangGraph is not initialized; "
            "ensure init_analysis_graph_runtime() runs during application startup."
        )
        raise RuntimeError(msg)
    return _compiled_graph


async def get_or_init_compiled_graph() -> Any:
    """Return compiled graph, initializing runtime on first use if needed."""
    try:
        return get_runtime_compiled_graph()
    except RuntimeError:
        await init_analysis_graph_runtime()
        return get_runtime_compiled_graph()


async def init_analysis_graph_runtime() -> None:
    """Open Postgres pool + run checkpoint migrations, or use MemorySaver fallback."""
    global _compiled_graph, _pool

    async with _init_lock:
        if _compiled_graph is not None:
            return

        settings = get_settings()
        raw_url = (settings.database_url or "").strip()

        if not raw_url:
            logger.warning(
                "langgraph_checkpointer_memory_fallback reason=database_url_empty",
            )
            _compiled_graph = compile_analysis_graph(checkpointer=_memory_saver())
            return

        conninfo = _normalize_psycopg_conninfo(raw_url)
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            # min_size=0 + short max_idle: the pool must drain to zero connections
            # when no run is in flight, otherwise it holds a serverless Postgres
            # (Neon) compute awake 24/7 for the life of the process.
            _pool = AsyncConnectionPool(
                conninfo=conninfo,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                min_size=0,
                max_size=10,
                max_idle=60.0,
                open=False,
                timeout=60.0,
            )
            await _pool.open()
            checkpointer = AsyncPostgresSaver(_pool, serde=checkpoint_serializer())
            await checkpointer.setup()
            _compiled_graph = compile_analysis_graph(checkpointer=checkpointer)
            logger.info("langgraph_checkpointer_ready backend=postgres")
        except Exception as exc:
            logger.warning(
                "langgraph_checkpointer_memory_fallback reason=postgres_init_failed error=%s",
                exc,
            )
            if _pool is not None:
                await _pool.close()
                _pool = None
            _compiled_graph = compile_analysis_graph(checkpointer=_memory_saver())


async def shutdown_analysis_graph_runtime() -> None:
    """Release the connection pool (app shutdown)."""
    global _compiled_graph, _pool

    async with _init_lock:
        if _pool is not None:
            await _pool.close()
            _pool = None
        _compiled_graph = None
