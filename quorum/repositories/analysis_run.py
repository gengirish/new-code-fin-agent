from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AnalysisRun


class AnalysisRunRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        ticker_symbol: str,
        config: dict,
        prompt_version: str = "v1",
        mode: str = "live",
        run_id: UUID | None = None,
        source: str | None = None,
    ) -> AnalysisRun:
        run = AnalysisRun(
            id=run_id,
            source=source,
            org_id=org_id,
            ticker_symbol=ticker_symbol.upper(),
            status="pending",
            mode=mode,
            prompt_version=prompt_version,
            config=config,
        )
        session.add(run)
        await session.flush()
        return run

    async def get_by_id(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> AnalysisRun | None:
        result = await session.execute(
            select(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def update_status(
        self,
        session: AsyncSession,
        run_id: UUID,
        *,
        org_id: UUID,
        status: str,
        error_message: str | None = None,
        conviction: float | None = None,
        cost_usd: float | None = None,
        mode: str | None = None,
    ) -> AnalysisRun | None:
        run = await self.get_by_id(session, run_id, org_id=org_id)
        if run is None:
            return None
        run.status = status
        if error_message is not None:
            run.error_message = error_message
        if conviction is not None:
            run.conviction = conviction
        if cost_usd is not None:
            run.cost_usd = cost_usd
        if mode is not None:
            run.mode = mode
        if status in ("completed", "failed", "cancelled"):
            run.completed_at = datetime.now(UTC)
        if status == "awaiting_review":
            run.review_requested_at = datetime.now(UTC)
        await session.flush()
        return run

    async def claim_status(
        self,
        session: AsyncSession,
        run_id: UUID,
        *,
        org_id: UUID,
        from_status: str,
        to_status: str,
    ) -> bool:
        """Move a run between statuses only if it is still in ``from_status``.

        A single conditional UPDATE, so two workers racing for the same run cannot both
        win. Returns whether this caller made the transition.
        """
        result = await session.execute(
            update(AnalysisRun)
            .where(
                AnalysisRun.id == run_id,
                AnalysisRun.org_id == org_id,
                AnalysisRun.status == from_status,
            )
            .values(status=to_status)
            .execution_options(synchronize_session="fetch")
        )
        await session.flush()
        return (result.rowcount or 0) == 1

    async def list_autopilot_due_for_approval(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        source: str,
        requested_before: datetime,
        limit: int,
    ) -> list[AnalysisRun]:
        """Autopilot runs that have waited for review since before ``requested_before``.

        Runs with no ``source`` or no ``review_requested_at`` (everything created before
        migration 019) never match.
        """
        result = await session.execute(
            select(AnalysisRun)
            .where(
                AnalysisRun.org_id == org_id,
                AnalysisRun.status == "awaiting_review",
                AnalysisRun.source == source,
                AnalysisRun.review_requested_at.is_not(None),
                AnalysisRun.review_requested_at <= requested_before,
            )
            .order_by(AnalysisRun.review_requested_at)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def set_data_quality(
        self,
        session: AsyncSession,
        run_id: UUID,
        *,
        org_id: UUID,
        data_quality: dict[str, Any],
        mode: str,
    ) -> AnalysisRun | None:
        run = await self.get_by_id(session, run_id, org_id=org_id)
        if run is None:
            return None
        run.data_quality = data_quality
        run.mode = mode
        await session.flush()
        return run

    async def reset_for_retry(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> AnalysisRun | None:
        run = await self.get_by_id(session, run_id, org_id=org_id)
        if run is None:
            return None
        run.status = "pending"
        run.error_message = None
        run.completed_at = None
        await session.flush()
        return run

    async def merge_config(
        self,
        session: AsyncSession,
        run_id: UUID,
        patch: dict[str, Any],
        *,
        org_id: UUID,
    ) -> AnalysisRun | None:
        run = await self.get_by_id(session, run_id, org_id=org_id)
        if run is None:
            return None
        merged = dict(run.config or {})
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                nested = dict(merged[key])
                nested.update(value)
                merged[key] = nested
            else:
                merged[key] = value
        run.config = merged
        await session.flush()
        return run

    async def count_for_org(self, session: AsyncSession, org_id: UUID) -> int:
        result = await session.execute(
            select(func.count()).select_from(AnalysisRun).where(AnalysisRun.org_id == org_id)
        )
        return int(result.scalar_one())

    async def count_by_status(self, session: AsyncSession, org_id: UUID) -> dict[str, int]:
        """Run rows per status for the org (every status, failed included)."""
        result = await session.execute(
            select(AnalysisRun.status, func.count())
            .where(AnalysisRun.org_id == org_id)
            .group_by(AnalysisRun.status)
        )
        return {str(status): int(count) for status, count in result.all()}

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        exclude_statuses: tuple[str, ...] = (),
    ) -> list[AnalysisRun]:
        query = select(AnalysisRun).where(AnalysisRun.org_id == org_id)
        if exclude_statuses:
            query = query.where(AnalysisRun.status.not_in(exclude_statuses))
        result = await session.execute(
            query.order_by(AnalysisRun.started_at.desc()).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def get_latest_completed_for_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        *,
        exclude_run_id: UUID | None = None,
    ) -> AnalysisRun | None:
        query = (
            select(AnalysisRun)
            .where(
                AnalysisRun.org_id == org_id,
                AnalysisRun.ticker_symbol == ticker_symbol.upper(),
                AnalysisRun.status == "completed",
            )
            .order_by(AnalysisRun.completed_at.desc())
            .limit(1)
        )
        if exclude_run_id is not None:
            query = query.where(AnalysisRun.id != exclude_run_id)
        result = await session.execute(query)
        return result.scalar_one_or_none()
