"""Builds the MCP server and the ASGI app mounted at ``/mcp``."""

from __future__ import annotations

from dataclasses import dataclass

from mcp.server.mcpserver import MCPServer
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from quorum.mcp_server.auth import ApiKeyAuthASGI
from quorum.mcp_server.tools import register_tools
from quorum.services.mcp_tool_service import McpToolService

MCP_PATH = "/mcp"

_INSTRUCTIONS = (
    "Quorum is an AI research team that produces auditable investment theses. Every "
    "claim links to evidence. Output is research tooling, not investment advice. "
    "Runs started here can be inspected but only a human can approve a decision, in "
    "the Quorum app."
)


@dataclass(frozen=True)
class McpMount:
    asgi_app: ASGIApp
    session_manager: StreamableHTTPSessionManager
    server: MCPServer


def build_mcp_mount(service: McpToolService | None = None) -> McpMount:
    server = MCPServer("quorum", instructions=_INSTRUCTIONS)
    register_tools(server, service or McpToolService())
    # Stateless + JSON responses: no server-side sessions to pin to one machine, and
    # each call is authenticated on its own. Bearer-key auth (no cookies) makes DNS
    # rebinding protection moot, and the Host header differs per deployment.
    server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    manager = server.session_manager
    return McpMount(
        asgi_app=ApiKeyAuthASGI(manager.handle_request),
        session_manager=manager,
        server=server,
    )
