from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Report


class ReportRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        analysis_run_id: UUID,
        storage_url: str,
        format: str,
        expires_at: datetime,
        watermark: str = "Not investment advice",
    ) -> Report:
        row = Report(
            org_id=org_id,
            analysis_run_id=analysis_run_id,
            storage_url=storage_url,
            format=format,
            expires_at=expires_at,
            watermark=watermark,
        )
        session.add(row)
        await session.flush()
        return row

    async def get_by_id(
        self, session: AsyncSession, report_id: UUID, *, org_id: UUID
    ) -> Report | None:
        result = await session.execute(
            select(Report).where(Report.id == report_id, Report.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_for_run(
        self, session: AsyncSession, analysis_run_id: UUID, *, org_id: UUID
    ) -> list[Report]:
        result = await session.execute(
            select(Report)
            .where(Report.analysis_run_id == analysis_run_id, Report.org_id == org_id)
            .order_by(Report.created_at.desc())
        )
        return list(result.scalars().all())

    async def list_for_org(self, session: AsyncSession, org_id: UUID) -> list[Report]:
        """Every report for the org, newest first, unpaginated (data export)."""
        result = await session.execute(
            select(Report).where(Report.org_id == org_id).order_by(Report.created_at.desc())
        )
        return list(result.scalars().all())
