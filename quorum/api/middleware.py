"""API middleware — compliance headers on all responses."""

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

QUORUM_DISCLAIMER = (
    "This is research tooling, not investment advice. "
    "Past performance does not guarantee future results."
)

DISCLAIMER_HEADER = "X-Quorum-Disclaimer"


class ComplianceDisclaimerMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers[DISCLAIMER_HEADER] = QUORUM_DISCLAIMER
        return response
