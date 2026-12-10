"""ASGI wrapper that authenticates ``/mcp`` requests with an org API key.

The resolved caller is held in a ContextVar for the duration of the request. The
server runs stateless, so each HTTP request is handled in its own task started inside
this call and sees the value set here.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from starlette.types import Receive, Scope, Send

from quorum.config import get_settings
from quorum.domain.auth import OrgContext
from quorum.domain.errors import AuthenticationError
from quorum.infra.db import get_session_factory
from quorum.services.api_key_service import ApiKeyService, is_api_key_token

_current_caller: ContextVar[OrgContext | None] = ContextVar("mcp_caller", default=None)


def current_caller() -> OrgContext:
    caller = _current_caller.get()
    if caller is None:  # defensive: the wrapper always sets it before dispatch
        raise AuthenticationError("Missing API key")
    return caller


def _bearer_token(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    return None


async def _reject(send: Send, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"www-authenticate", b'Bearer realm="quorum-mcp"'),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


Handler = Callable[[Scope, Receive, Send], Awaitable[None]]


class ApiKeyAuthASGI:
    def __init__(self, handler: Handler, *, api_keys: ApiKeyService | None = None) -> None:
        self._handler = handler
        self._api_keys = api_keys or ApiKeyService()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._handler(scope, receive, send)
            return

        token = _bearer_token(scope)
        if token is None or not is_api_key_token(token):
            await _reject(send, "Missing or invalid API key")
            return

        factory = get_session_factory(get_settings())
        async with factory() as session:
            try:
                auth = await self._api_keys.authenticate(session, token)
                await session.commit()  # last_used_at + api_call usage row
            except AuthenticationError as exc:
                await session.rollback()
                await _reject(send, exc.detail)
                return

        caller = OrgContext(
            org_id=auth.org_id,
            user_id=auth.user_id,
            role=auth.role,
            scopes=auth.scopes,
            api_key_id=auth.api_key_id,
        )
        reset = _current_caller.set(caller)
        try:
            await self._handler(scope, receive, send)
        finally:
            _current_caller.reset(reset)
