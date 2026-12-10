"""Hourly sweep that auto-approves unreviewed autopilot runs (QA D9, option a)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from quorum.config import get_settings
from quorum.domain.errors import QuorumError
from quorum.infra.db import get_session_factory
from quorum.services.autopilot_approval_service import AutopilotApprovalService

logger = logging.getLogger(__name__)

# Each approval resumes one paused graph (the PM node plus finalisation).
AUTO_APPROVE_JOB_TIMEOUT = 1800


async def autopilot_auto_approve_task(ctx: dict, now_iso: str | None = None) -> dict[str, Any]:
    """Approve every autopilot run whose review window has closed, org by org.

    One run per session and commit, so a failure costs only that run (which the service
    marks failed) and a run a person is reviewing right now is skipped, not overwritten.
    """
    settings = get_settings()
    service = AutopilotApprovalService(settings=settings)
    if not service.enabled:
        logger.info("autopilot_auto_approve_task: disabled (AUTOPILOT_AUTO_APPROVE_HOURS<=0)")
        return {"status": "disabled", "approved": 0, "skipped": 0, "failed": 0}

    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    factory = get_session_factory(settings)
    approved = skipped = failed = 0

    async with factory() as session:
        org_ids = await service.list_org_ids(session)

    for org_id in org_ids:
        async with factory() as session:
            run_ids = await service.due_run_ids(session, org_id, now)
        for run_id in run_ids:
            async with factory() as session:
                try:
                    await service.approve(session, org_id, run_id, now)
                    await session.commit()
                    approved += 1
                    logger.info(
                        "autopilot run auto-approved",
                        extra={"org_id": str(org_id), "run_id": str(run_id)},
                    )
                except QuorumError as exc:
                    # Reviewed or claimed meanwhile (ConflictError), or not eligible
                    # (PermissionDeniedError): raised before any change to the run.
                    await session.rollback()
                    skipped += 1
                    logger.info("autopilot auto-approve skipped %s: %s", run_id, exc)
                except Exception:
                    failed += 1
                    logger.exception("autopilot auto-approve failed for run %s", run_id)

    logger.info(
        "autopilot_auto_approve_task: approved=%d skipped=%d failed=%d",
        approved,
        skipped,
        failed,
    )
    return {"status": "ok", "approved": approved, "skipped": skipped, "failed": failed}
