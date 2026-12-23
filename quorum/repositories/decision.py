from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Decision


class DecisionRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        analysis_run_id: UUID,
        ticker: str,
        action: str,
        conviction: float,
        thesis_summary: str,
        dissent_summary: str = "",
        decided_at: datetime | None = None,
        decision_id: UUID | None = None,
    ) -> Decision:
        from datetime import UTC

        row = Decision(
            id=decision_id,
            org_id=org_id,
            analysis_run_id=analysis_run_id,
            ticker=ticker.upper(),
            action=action,
            conviction=conviction,
            thesis_summary=thesis_summary,
            dissent_summary=dissent_summary,
            decided_at=decided_at or datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        return row

    async def get_by_id(
        self, session: AsyncSession, decision_id: UUID, *, org_id: UUID
    ) -> Decision | None:
        result = await session.execute(
            select(Decision).where(Decision.id == decision_id, Decision.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def mark_shipped(
        self,
        session: AsyncSession,
        decision_id: UUID,
        org_id: UUID,
        destination: str,
    ) -> Decision | None:
        decision = await self.get_by_id(session, decision_id, org_id=org_id)
        if decision is None:
            return None
        decision.shipped_to = destination
        decision.shipped_at = datetime.now(UTC)
        await session.flush()
        return decision

    async def set_forecast(
        self,
        session: AsyncSession,
        decision_id: UUID,
        *,
        org_id: UUID,
        p_outperform: float | None,
        flags: list[str],
        finalization_source: str | None,
    ) -> Decision | None:
        """Attach the PM forecast to a freshly created decision.

        Write-once: a decision that already carries a forecast or finalization source is
        left untouched, so re-running finalization can never rewrite a recorded forecast.
        """
        decision = await self.get_by_id(session, decision_id, org_id=org_id)
        if decision is None:
            return None
        if decision.p_outperform is None and not decision.p_outperform_flags:
            decision.p_outperform = p_outperform
            decision.p_outperform_flags = list(flags)
        if decision.finalization_source is None:
            decision.finalization_source = finalization_source
        await session.flush()
        return decision

    async def get_by_run_id(
        self, session: AsyncSession, analysis_run_id: UUID, *, org_id: UUID
    ) -> Decision | None:
        result = await session.execute(
            select(Decision).where(
                Decision.analysis_run_id == analysis_run_id, Decision.org_id == org_id
            )
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        ticker: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Decision]:
        stmt = select(Decision).where(Decision.org_id == org_id)
        if ticker is not None:
            stmt = stmt.where(Decision.ticker == ticker.upper())
        stmt = stmt.order_by(Decision.decided_at.desc()).limit(limit).offset(offset)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def search_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        ticker: str | None = None,
        since: datetime | None = None,
        rating: str | None = None,
        limit: int = 20,
    ) -> list[Decision]:
        stmt = select(Decision).where(Decision.org_id == org_id)
        if ticker is not None:
            stmt = stmt.where(Decision.ticker == ticker.upper())
        if since is not None:
            stmt = stmt.where(Decision.decided_at >= since)
        if rating is not None:
            stmt = stmt.where(func.lower(Decision.action) == rating.lower())
        result = await session.execute(stmt.order_by(Decision.decided_at.desc()).limit(limit))
        return list(result.scalars().all())

    async def list_all_for_org(self, session: AsyncSession, org_id: UUID) -> list[Decision]:
        """Every decision for the org, newest first, unpaginated (data export)."""
        result = await session.execute(
            select(Decision).where(Decision.org_id == org_id).order_by(Decision.decided_at.desc())
        )
        return list(result.scalars().all())

    async def count_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        ticker: str | None = None,
    ) -> int:
        from sqlalchemy import func

        stmt = select(func.count()).select_from(Decision).where(Decision.org_id == org_id)
        if ticker is not None:
            stmt = stmt.where(Decision.ticker == ticker.upper())
        result = await session.execute(stmt)
        return int(result.scalar_one())
