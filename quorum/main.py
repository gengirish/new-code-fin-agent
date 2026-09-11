from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from quorum.agents.graph_runtime import shutdown_analysis_graph_runtime
from quorum.api.middleware import ComplianceDisclaimerMiddleware, ObservabilityMiddleware
from quorum.api.v1.router import router as v1_router
from quorum.config import get_settings
from quorum.infra.db import dispose_engine, get_engine
from quorum.infra.production import validate_production_settings
from quorum.infra.telemetry import init_telemetry, shutdown_telemetry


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
    )

    app.include_router(v1_router, prefix="/api/v1")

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
