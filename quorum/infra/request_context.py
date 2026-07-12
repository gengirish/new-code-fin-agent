"""Per-request context for correlation IDs and structured logging."""

from __future__ import annotations

from contextvars import ContextVar
from uuid import uuid4

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_org_id: ContextVar[str | None] = ContextVar("org_id", default=None)


def generate_request_id() -> str:
    return uuid4().hex


def set_request_id(request_id: str) -> None:
    _request_id.set(request_id)


def get_request_id() -> str | None:
    return _request_id.get()


def set_org_id(org_id: str | None) -> None:
    _org_id.set(org_id)


def get_org_id() -> str | None:
    return _org_id.get()


def clear_request_context() -> None:
    _request_id.set(None)
    _org_id.set(None)
