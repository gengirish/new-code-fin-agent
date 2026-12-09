"""MCP tool definitions. Thin: the caller is authenticated upstream; each tool calls
exactly one service method. No tool approves, resumes, or edits a PM decision."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import get_settings
from quorum.domain.auth import OrgContext
from quorum.domain.errors import QuorumError
from quorum.infra.db import get_session_factory
from quorum.mcp_server.auth import current_caller
from quorum.services.mcp_tool_service import McpToolService

_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


class ToolFailureError(ToolError):
    """A failure whose message is safe to show the MCP client."""


def _uuid(value: str, field: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise ToolFailureError(f"{field} must be a UUID") from exc


@asynccontextmanager
async def _tool_session() -> AsyncIterator[AsyncSession]:
    factory = get_session_factory(get_settings())
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except QuorumError:
            # Keep the audit row of a denied or failed call.
            await session.commit()
            raise
        except Exception:
            await session.rollback()
            raise


async def _run(
    call: Callable[[AsyncSession, OrgContext], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    caller = current_caller()
    try:
        async with _tool_session() as session:
            return await call(session, caller)
    except QuorumError as exc:
        raise ToolFailureError(exc.detail) from exc


def register_tools(server: MCPServer, service: McpToolService) -> None:
    @server.tool(annotations=_WRITE)
    async def start_analysis(
        ticker: Annotated[str, Field(description="Ticker symbol, e.g. NVDA")],
        as_of: Annotated[
            str | None, Field(description="Optional past trade date, YYYY-MM-DD")
        ] = None,
    ) -> dict[str, Any]:
        """Queue a Quorum research run and return its run_id immediately (scope runs:write).

        The run takes minutes. Poll get_run_status, then call get_thesis. The final
        decision is approved by a human in the Quorum app; this server cannot approve it.
        """
        return await _run(lambda s, c: service.start_analysis(s, c, ticker, as_of))

    @server.tool(annotations=_READ_ONLY)
    async def get_run_status(run_id: str) -> dict[str, Any]:
        """Stage, progress and mode (live/stub) of a run (scope runs:read)."""
        rid = _uuid(run_id, "run_id")
        return await _run(lambda s, c: service.get_run_status(s, c, rid))

    @server.tool(annotations=_READ_ONLY)
    async def get_thesis(run_id: str) -> dict[str, Any]:
        """Rating, conviction, bull/bear/risk summaries, dissent and claims with evidence
        spans and source URLs for a run (scope runs:read)."""
        rid = _uuid(run_id, "run_id")
        return await _run(lambda s, c: service.get_thesis(s, c, rid))

    @server.tool(annotations=_READ_ONLY)
    async def search_journal(
        ticker: str | None = None,
        since: Annotated[str | None, Field(description="YYYY-MM-DD, inclusive")] = None,
        rating: Annotated[str | None, Field(description="e.g. buy, hold, sell")] = None,
    ) -> dict[str, Any]:
        """Past decisions with their measured outcomes, newest first (scope journal:read)."""
        return await _run(lambda s, c: service.search_journal(s, c, ticker, since, rating))

    @server.tool(annotations=_READ_ONLY)
    async def get_decision(decision_id: str) -> dict[str, Any]:
        """One decision with outcomes per horizon and its lesson (scope journal:read)."""
        did = _uuid(decision_id, "decision_id")
        return await _run(lambda s, c: service.get_decision(s, c, did))

    @server.tool(annotations=_READ_ONLY)
    async def get_calibration() -> dict[str, Any]:
        """The organization's own hit rate and calibration (scope journal:read)."""
        return await _run(lambda s, c: service.get_calibration(s, c))

    @server.tool(annotations=_READ_ONLY)
    async def get_evidence(evidence_id: str) -> dict[str, Any]:
        """Full evidence span and source metadata; licensed content is withheld
        (scope evidence:read)."""
        eid = _uuid(evidence_id, "evidence_id")
        return await _run(lambda s, c: service.get_evidence(s, c, eid))
