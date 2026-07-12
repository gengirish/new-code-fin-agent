"""API middleware — compliance headers and request observability."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from quorum.infra.request_context import (
    clear_request_context,
    generate_request_id,
    set_request_id,
)
from quorum.infra.telemetry import get_tracer, log_http_request

QUORUM_DISCLAIMER = (
    "This is research tooling, not investment advice. "
    "Past performance does not guarantee future results."
)

DISCLAIMER_HEADER = "X-Quorum-Disclaimer"
REQUEST_ID_HEADER = "X-Request-ID"


class ComplianceDisclaimerMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers[DISCLAIMER_HEADER] = QUORUM_DISCLAIMER
        return response


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach correlation IDs, emit access logs, and optional OTel spans."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or generate_request_id()
        set_request_id(request_id)

        start = time.perf_counter()
        status_code = 500
        response: Response | None = None

        tracer = get_tracer()
        span_context = (
            tracer.start_as_current_span(
                "http.request",
                attributes={
                    "http.method": request.method,
                    "http.route": request.url.path,
                    "http.request_id": request_id,
                },
            )
            if tracer is not None
            else None
        )

        try:
            if span_context is not None:
                with span_context:
                    response = await call_next(request)
                    status_code = response.status_code
            else:
                response = await call_next(request)
                status_code = response.status_code
        except Exception:
            raise
        finally:
            duration_ms = (time.perf_counter() - start) * 1000
            log_http_request(
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
            clear_request_context()

        assert response is not None
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
