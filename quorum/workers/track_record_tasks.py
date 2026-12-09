"""Arq tasks for the forward track record (see docs/TRACK_RECORD.md)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from quorum.config import get_settings
from quorum.infra.db import get_session_factory, set_org_context
from quorum.services.analysis_service import AnalysisService
from quorum.services.track_record_scoring import TrackRecordScoringService
from quorum.services.track_record_service import TrackRecordService
from quorum.workers.tasks import run_analysis_task

logger = logging.getLogger(__name__)

# 25 sequential full-graph runs at ~200s each is ~85 minutes; leave generous headroom.
TRACK_RECORD_JOB_TIMEOUT = 6 * 3600


async def _run_one(
    ctx: dict,
    factory: Any,
    service: TrackRecordService,
    org_id: UUID,
    ticker: str,
    *,
    batch_id: str,
    universe_version: str,
) -> bool:
    """Run, auto-finalize and record one ticker. Returns True when an entry was appended."""
    settings = get_settings()
    analysis = AnalysisService(settings=settings)
    async with factory() as session:
        if await service.is_recorded(session, org_id, batch_id, ticker):
            logger.info("track record: %s already recorded for %s", ticker, batch_id)
            return False

    run_id = uuid4()
    async with factory() as session:
        await set_org_context(session, org_id)
        await analysis.create_run(session, org_id, ticker, run_id=run_id, source="track_record")
        await session.commit()

    await run_analysis_task(ctx, str(run_id), str(org_id), ticker)

    async with factory() as session:
        await set_org_context(session, org_id)
        await analysis.auto_finalize_run(session, org_id, run_id)
        await session.commit()

    async with factory() as session:
        entry = await service.record_decision(
            session, org_id, run_id, batch_id=batch_id, universe_version=universe_version
        )
        await session.commit()
    return entry is not None


async def track_record_weekly_task(ctx: dict, on_date: str | None = None) -> dict[str, Any]:
    """Weekly cron: run this ISO week's 25-ticker slice and seal the batch digest.

    Live mode only. Without LLM keys (or with any stub flag) it skips and logs; it never
    writes stub records. A failing ticker is logged and listed as missing in the sealed
    batch; it does not stop the rest of the slice.
    """
    settings = get_settings()
    service = TrackRecordService(settings=settings)
    ok, reason = service.preflight()
    if not ok:
        logger.warning("track_record_weekly_task skipped: %s", reason)
        return {"status": "skipped", "reason": reason}

    org_id = service.org_id()
    assert org_id is not None
    today = datetime.fromisoformat(on_date).date() if on_date else datetime.now(UTC).date()
    plan = service.plan_week(today)
    factory = get_session_factory(settings)

    async with factory() as session:
        if await service.is_sealed(session, org_id, plan.batch_id):
            logger.info("track_record_weekly_task: %s already sealed", plan.batch_id)
            return {"status": "already_sealed", "batch_id": plan.batch_id}

    recorded: list[str] = []
    missing: list[str] = []
    for ticker in plan.tickers:
        try:
            appended = await _run_one(
                ctx,
                factory,
                service,
                org_id,
                ticker,
                batch_id=plan.batch_id,
                universe_version=plan.universe_version,
            )
        except Exception:
            logger.exception("track record: %s failed for %s", ticker, plan.batch_id)
            missing.append(ticker)
            continue
        (recorded if appended else missing).append(ticker)

    async with factory() as session:
        batch = await service.seal_batch(
            session,
            org_id,
            batch_id=plan.batch_id,
            universe_version=plan.universe_version,
            missing_tickers=missing,
        )
        await session.commit()
        digest = batch.digest
    logger.info(
        "track_record_weekly_task sealed %s recorded=%d missing=%d",
        plan.batch_id,
        len(recorded),
        len(missing),
    )
    return {
        "status": "ok",
        "batch_id": plan.batch_id,
        "recorded": len(recorded),
        "missing": missing,
        "digest": digest,
    }


async def track_record_score_task(ctx: dict) -> dict[str, Any]:
    """Nightly cron: score matured track-record decisions and store a snapshot."""
    settings = get_settings()
    org_id = TrackRecordService(settings=settings).org_id()
    if org_id is None:
        logger.warning("track_record_score_task skipped: TRACK_RECORD_ORG_ID not set")
        return {"status": "skipped", "reason": "TRACK_RECORD_ORG_ID is not set"}
    factory = get_session_factory(settings)
    async with factory() as session:
        snapshot = await TrackRecordScoringService().compute_and_store(session, org_id)
        await session.commit()
        return {"status": "ok", "sample_size": snapshot.sample_size}
