"""GDPR-style data export and deletion request handling."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import (
    AnalysisRun,
    AuditLog,
    Decision,
    Membership,
    Organization,
    Report,
    Watchlist,
)
from quorum.infra.db import set_org_context
from quorum.repositories.audit_log import AuditLogRepository


class ComplianceService:
    def __init__(self, *, audit_repo: AuditLogRepository | None = None) -> None:
        self._audit_repo = audit_repo or AuditLogRepository()

    async def export_org_data(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        actor_user_id: UUID | None,
    ) -> dict[str, object]:
        await set_org_context(session, org_id)
        org = await session.get(Organization, org_id)
        if org is None:
            return {"org_id": str(org_id), "found": False}

        await self._audit_repo.append(
            session,
            AuditLog(
                org_id=org_id,
                actor_user_id=actor_user_id,
                action="data_export",
                resource_type="organization",
                resource_id=org_id,
                metadata_={"format": "json"},
            ),
        )

        memberships = await self._list_memberships(session, org_id)
        analysis_runs = await self._list_analysis_runs(session, org_id)
        decisions = await self._list_decisions(session, org_id)
        watchlists = await self._list_watchlists(session, org_id)
        reports = await self._list_reports(session, org_id)

        return {
            "org_id": str(org_id),
            "found": True,
            "organization": {
                "id": str(org.id),
                "name": org.name,
                "slug": org.slug,
                "created_at": org.created_at.isoformat(),
            },
            "memberships": memberships,
            "analysis_runs": analysis_runs,
            "decisions": decisions,
            "watchlists": watchlists,
            "reports": reports,
            "disclaimer": (
                "This export is for data portability only. "
                "Quorum output is research tooling, not investment advice."
            ),
        }

    async def request_data_deletion(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        actor_user_id: UUID | None,
        reason: str | None = None,
    ) -> dict[str, object]:
        await set_org_context(session, org_id)
        entry = await self._audit_repo.append(
            session,
            AuditLog(
                org_id=org_id,
                actor_user_id=actor_user_id,
                action="data_deletion_requested",
                resource_type="organization",
                resource_id=org_id,
                metadata_={"reason": reason or "", "status": "pending_manual_review"},
            ),
        )
        return {
            "request_id": str(entry.id),
            "status": "accepted",
            "message": (
                "Deletion request recorded. Quorum will process within 30 days "
                "(stub — manual review required in Phase 8 scaffold)."
            ),
        }

    @staticmethod
    async def _list_memberships(session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        result = await session.execute(
            select(Membership).where(Membership.org_id == org_id).order_by(Membership.created_at)
        )
        return [
            {
                "id": str(row.id),
                "user_id": str(row.user_id),
                "role": row.role,
                "created_at": row.created_at.isoformat(),
            }
            for row in result.scalars().all()
        ]

    @staticmethod
    async def _list_analysis_runs(session: AsyncSession, org_id: UUID) -> list[dict[str, object]]:
        result = await session.execute(
            select(AnalysisRun)
            .where(AnalysisRun.org_id == org_id)
            .order_by(AnalysisRun.started_at.desc())
            .limit(500)
        )
        return [
            {
                "id": str(row.id),
                "ticker_symbol": row.ticker_symbol,
                "status": row.status,
                "mode": row.mode,
                "started_at": row.started_at.isoformat(),
                "completed_at": row.completed_at.isoformat() if row.completed_at else None,
            }
            for row in result.scalars().all()
        ]

    @staticmethod
    async def _list_decisions(session: AsyncSession, org_id: UUID) -> list[dict[str, object]]:
        result = await session.execute(
            select(Decision).where(Decision.org_id == org_id).order_by(Decision.decided_at.desc())
        )
        return [
            {
                "id": str(row.id),
                "ticker": row.ticker,
                "action": row.action,
                "conviction": row.conviction,
                "decided_at": row.decided_at.isoformat(),
            }
            for row in result.scalars().all()
        ]

    @staticmethod
    async def _list_watchlists(session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        result = await session.execute(
            select(Watchlist).where(Watchlist.org_id == org_id).order_by(Watchlist.created_at)
        )
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "created_at": row.created_at.isoformat(),
            }
            for row in result.scalars().all()
        ]

    @staticmethod
    async def _list_reports(session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        result = await session.execute(
            select(Report).where(Report.org_id == org_id).order_by(Report.created_at.desc())
        )
        return [
            {
                "id": str(row.id),
                "analysis_run_id": str(row.analysis_run_id),
                "format": row.format,
                "created_at": row.created_at.isoformat(),
            }
            for row in result.scalars().all()
        ]
