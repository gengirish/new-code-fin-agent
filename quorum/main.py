from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from starlette.routing import Route

from quorum.agents.graph_runtime import shutdown_analysis_graph_runtime
from quorum.api.middleware import ComplianceDisclaimerMiddleware, ObservabilityMiddleware
from quorum.api.v1.router import router as v1_router
from quorum.config import get_settings
from quorum.domain.errors import (
    AuthenticationError,
    BadRequestError,
    ConfigurationError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    PermissionDeniedError,
    QuorumError,
    ServiceUnavailableError,
    UnsupportedMediaTypeError,
    ValidationFailedError,
)
from quorum.infra.db import dispose_engine, get_engine
from quorum.infra.production import validate_production_settings
from quorum.infra.telemetry import init_telemetry, shutdown_telemetry
from quorum.mcp_server import MCP_PATH, build_mcp_mount

# Domain error -> HTTP status. Subclasses inherit their nearest mapped ancestor's code.
_ERROR_STATUS: dict[type[QuorumError], int] = {
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    BadRequestError: status.HTTP_400_BAD_REQUEST,
    PermissionDeniedError: status.HTTP_403_FORBIDDEN,
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ConflictError: status.HTTP_409_CONFLICT,
    ConfigurationError: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ServiceUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    InvalidInputError: 422,
    PayloadTooLargeError: 413,
    UnsupportedMediaTypeError: 415,
    ValidationFailedError: 422,
}


async def quorum_error_handler(request: Request, exc: QuorumError) -> Response:
    status_code = next(
        (_ERROR_STATUS[cls] for cls in type(exc).__mro__ if cls in _ERROR_STATUS),
        status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
    # Delegate to FastAPI's HTTPException handler so the response (body shape,
    # headers) is identical to what services produced when they raised HTTPException.
    return await http_exception_handler(
        request, HTTPException(status_code=status_code, detail=exc.detail)
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    validate_production_settings(settings)
    init_telemetry(settings)
    get_engine(settings)
    # The graph runtime (and its Postgres checkpointer pool) is initialized lazily by
    # get_or_init_compiled_graph(). Opening it at boot would hold a DB connection for
    # the machine's whole lifetime; analysis runs happen in the worker, not here.
    try:
        async with app.state.mcp.session_manager.run():
            yield
    finally:
        await shutdown_analysis_graph_runtime()
        await dispose_engine()
        shutdown_telemetry()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Quorum API",
        description="Defensible, auditable investment theses",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )

    app.add_middleware(ComplianceDisclaimerMiddleware)
    app.add_middleware(ObservabilityMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # Lets the browser read the research record hash from a cross-origin PDF download.
        expose_headers=["X-Content-SHA256"],
    )

    app.add_exception_handler(QuorumError, quorum_error_handler)  # type: ignore[arg-type]

    app.include_router(v1_router, prefix="/api/v1")

    # MCP Streamable HTTP endpoint (API-key bearer auth; see docs/MCP.md).
    app.state.mcp = build_mcp_mount()
    app.router.routes.append(Route(MCP_PATH, endpoint=app.state.mcp.asgi_app))

    @app.get("/health", include_in_schema=False)
    async def root_health() -> RedirectResponse:
        return RedirectResponse(url="/api/v1/health", status_code=307)

    return app


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "quorum.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )


app = create_app()
