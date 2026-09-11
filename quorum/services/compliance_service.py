"""GDPR-style data export and deletion request handling."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.infra.db import set_org_context
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.membership import MembershipRepository
from quorum.repositories.organization import OrganizationRepository
from quorum.repositories.report import ReportRepository
from quorum.repositories.watchlist import WatchlistRepository
from quorum.services.audit_service import AuditService

# Cap on analysis runs included in a single export.
_EXPORT_RUN_LIMIT = 500


class ComplianceService:
    def __init__(
        self,
        *,
        audit_service: AuditService | None = None,
        membership_repo: MembershipRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
        decision_repo: DecisionRepository | None = None,
        watchlist_repo: WatchlistRepository | None = None,
        report_repo: ReportRepository | None = None,
        org_repo: OrganizationRepository | None = None,
    ) -> None:
        self._audit_service = audit_service or AuditService()
        self._membership_repo = membership_repo or MembershipRepository()
        self._run_repo = run_repo or AnalysisRunRepository()
        self._decision_repo = decision_repo or DecisionRepository()
        self._watchlist_repo = watchlist_repo or WatchlistRepository()
        self._report_repo = report_repo or ReportRepository()
        self._org_repo = org_repo or OrganizationRepository()

    async def export_org_data(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        actor_user_id: UUID | None,
    ) -> dict[str, object]:
        await set_org_context(session, org_id)
        org = await self._org_repo.get_by_id(session, org_id)
        if org is None:
            return {"org_id": str(org_id), "found": False}

        await self._audit_service.record(
            session,
            org_id,
            AuditAction.DATA_EXPORT,
            AuditResourceType.ORGANIZATION,
            actor_user_id=actor_user_id,
            resource_id=org_id,
            metadata={"format": "json"},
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
        entry = await self._audit_service.record(
            session,
            org_id,
            AuditAction.DATA_DELETION_REQUESTED,
            AuditResourceType.ORGANIZATION,
            actor_user_id=actor_user_id,
            resource_id=org_id,
            metadata={"reason": reason or "", "status": "pending_manual_review"},
        )
        return {
            "request_id": str(entry.id),
            "status": "accepted",
            "message": (
                "Deletion request recorded. Quorum will process within 30 days "
                "(stub — manual review required in Phase 8 scaffold)."
            ),
        }

    async def _list_memberships(self, session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        rows = await self._membership_repo.list_org_members(session, org_id)
        return [
            {
                "id": str(row.id),
                "user_id": str(row.user_id),
                "role": row.role,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    async def _list_analysis_runs(
        self, session: AsyncSession, org_id: UUID
    ) -> list[dict[str, object]]:
        rows = await self._run_repo.list_for_org(session, org_id, limit=_EXPORT_RUN_LIMIT)
        return [
            {
                "id": str(row.id),
                "ticker_symbol": row.ticker_symbol,
                "status": row.status,
                "mode": row.mode,
                "started_at": row.started_at.isoformat(),
                "completed_at": row.completed_at.isoformat() if row.completed_at else None,
            }
            for row in rows
        ]

    async def _list_decisions(self, session: AsyncSession, org_id: UUID) -> list[dict[str, object]]:
        rows = await self._decision_repo.list_all_for_org(session, org_id)
        return [
            {
                "id": str(row.id),
                "ticker": row.ticker,
                "action": row.action,
                "conviction": row.conviction,
                "decided_at": row.decided_at.isoformat(),
            }
            for row in rows
        ]

    async def _list_watchlists(self, session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        rows = await self._watchlist_repo.list_all_for_org(session, org_id)
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    async def _list_reports(self, session: AsyncSession, org_id: UUID) -> list[dict[str, str]]:
        rows = await self._report_repo.list_for_org(session, org_id)
        return [
            {
                "id": str(row.id),
                "analysis_run_id": str(row.analysis_run_id),
                "format": row.format,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
