"""Auto-approve autopilot runs nobody reviewed in time (QA D9, option a).

The nightly watchlist cron starts runs that pause for human review. This service finds the
ones that have waited longer than ``AUTOPILOT_AUTO_APPROVE_HOURS`` and lets the real PM node
finalise them, stamped ``autopilot_auto_approved``. A person can still review a run at any
point inside the window; whoever claims it first wins (``AnalysisRunRepository.claim_status``).

Scope guard: only runs with ``source = 'watchlist_autopilot'`` and a ``review_requested_at``
are eligible. Runs created before migration 019 have neither, so the old backlog is never
touched.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.approval import AUTOPILOT_AUTO_APPROVED, AUTOPILOT_SOURCE
from quorum.domain.models import AnalysisRun
from quorum.infra.db import set_org_context
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.services.analysis_service import AnalysisService
from quorum.services.memory_service import MemoryService

logger = logging.getLogger(__name__)


class AutopilotApprovalService:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        analysis_service: AnalysisService | None = None,
        memory_service: MemoryService | None = None,
        run_repo: AnalysisRunRepository | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._analysis = analysis_service or AnalysisService(settings=self._settings)
        self._memory = memory_service or MemoryService()
        self._run_repo = run_repo or AnalysisRunRepository()

    @property
    def window_hours(self) -> float:
        return float(self._settings.autopilot_auto_approve_hours)

    @property
    def enabled(self) -> bool:
        return self.window_hours > 0

    async def list_org_ids(self, session: AsyncSession) -> list[UUID]:
        return await self._memory.list_active_org_ids(session)

    async def due_run_ids(self, session: AsyncSession, org_id: UUID, now: datetime) -> list[UUID]:
        """Autopilot runs in ``org_id`` whose review window closed before ``now``."""
        if not self.enabled:
            return []
        await set_org_context(session, org_id)
        runs = await self._run_repo.list_autopilot_due_for_approval(
            session,
            org_id,
            source=AUTOPILOT_SOURCE,
            requested_before=now - timedelta(hours=self.window_hours),
            limit=max(1, int(self._settings.autopilot_auto_approve_max_per_sweep)),
        )
        return [run.id for run in runs]

    async def approve(
        self, session: AsyncSession, org_id: UUID, run_id: UUID, now: datetime
    ) -> AnalysisRun:
        """Finalise one due run with the real PM decision, labelled auto-approved."""
        return await self._analysis.auto_finalize_run(
            session,
            org_id,
            run_id,
            finalization_source=AUTOPILOT_AUTO_APPROVED,
            now=now,
        )
