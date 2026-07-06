from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from quorum.api.deps import SettingsDep
from quorum.api.v1 import admin as admin_router
from quorum.api.v1 import analysis as analysis_router
from quorum.api.v1 import auth as auth_router
from quorum.api.v1 import billing as billing_router
from quorum.api.v1 import compliance as compliance_router
from quorum.api.v1 import ingestion as ingestion_router
from quorum.api.v1 import internal as internal_router
from quorum.api.v1 import journal as journal_router
from quorum.api.v1 import keys as keys_router
from quorum.api.v1 import reports as reports_router
from quorum.api.v1 import watchlists as watchlists_router
from quorum.infra.db import get_engine
from quorum.infra.redis_client import ping_redis

router = APIRouter()
router.include_router(auth_router.router)
router.include_router(keys_router.router)
router.include_router(ingestion_router.router)
router.include_router(analysis_router.router)
router.include_router(journal_router.router)
router.include_router(watchlists_router.router)
router.include_router(reports_router.router)
router.include_router(internal_router.router)
router.include_router(billing_router.router)
router.include_router(compliance_router.router)
router.include_router(admin_router.router)


class HealthResponse(BaseModel):
    status: str
    db: str
    redis: str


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

    if await ping_redis(settings):
        redis_status = "up"

    overall = "ok" if db_status == "up" and redis_status == "up" else "degraded"
    return HealthResponse(status=overall, db=db_status, redis=redis_status)
