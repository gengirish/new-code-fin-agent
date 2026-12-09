from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.api.deps import SettingsDep
from quorum.api.v1 import admin as admin_router
from quorum.api.v1 import analysis as analysis_router
from quorum.api.v1 import auth as auth_router
from quorum.api.v1 import billing as billing_router
from quorum.api.v1 import compliance as compliance_router
from quorum.api.v1 import data_connections as data_connections_router
from quorum.api.v1 import documents as documents_router
from quorum.api.v1 import ingestion as ingestion_router
from quorum.api.v1 import internal as internal_router
from quorum.api.v1 import journal as journal_router
from quorum.api.v1 import keys as keys_router
from quorum.api.v1 import reports as reports_router
from quorum.api.v1 import watchlists as watchlists_router
from quorum.infra.db import get_engine
from quorum.infra.fallback_metrics import count_degraded_runs_24h
from quorum.infra.redis_client import get_redis, ping_redis
from quorum.ingestion.base import ingestion_stub_enabled

router = APIRouter()
router.include_router(auth_router.router)
router.include_router(keys_router.router)
router.include_router(ingestion_router.router)
router.include_router(documents_router.router)
router.include_router(analysis_router.router)
router.include_router(journal_router.router)
router.include_router(watchlists_router.router)
router.include_router(reports_router.router)
router.include_router(internal_router.router)
router.include_router(billing_router.router)
router.include_router(compliance_router.router)
router.include_router(admin_router.router)
router.include_router(data_connections_router.router)


class HealthResponse(BaseModel):
    status: str
    db: str
    redis: str
    # "live" only when neither LLM nor ingestion runs in stub mode — the guarantee
    # a demo needs (no stub banner, real market data). "stub" otherwise.
    mode: str
    llm: str
    ingestion: str
    # Runs that fell back to stub evidence in the last 24h; null if Redis is down.
    fallbacks_24h: int | None = None


class LivenessResponse(BaseModel):
    status: str


@router.get("/health/live", response_model=LivenessResponse)
async def health_live() -> LivenessResponse:
    """Process liveness only — never touches Postgres or Redis.

    Platform health checks (Fly, load balancers, uptime monitors) must poll this,
    not `/health`. A timer-driven `SELECT 1` keeps a serverless Postgres compute
    (Neon) from ever autosuspending, which bills 24/7 compute on an idle database.
    """
    return LivenessResponse(status="ok")


@router.get("/health", response_model=HealthResponse)
async def health(settings: SettingsDep) -> HealthResponse:
    db_status = "down"
    redis_status = "down"

    try:
        engine = get_engine(settings)
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_status = "up"
    except Exception:
        db_status = "down"

    fallbacks_24h: int | None = None
    if await ping_redis(settings):
        redis_status = "up"
        fallbacks_24h = await count_degraded_runs_24h(get_redis(settings))

    llm_mode = "stub" if stub_mode_enabled() else "live"
    ingestion_mode = "stub" if ingestion_stub_enabled() else "live"
    overall = "ok" if db_status == "up" and redis_status == "up" else "degraded"
    mode = "live" if llm_mode == "live" and ingestion_mode == "live" else "stub"
    return HealthResponse(
        status=overall,
        db=db_status,
        redis=redis_status,
        mode=mode,
        llm=llm_mode,
        ingestion=ingestion_mode,
        fallbacks_24h=fallbacks_24h,
    )
