"""Thesis-change alerts when conviction or stance shifts on re-run."""

from __future__ import annotations

import asyncio
import logging
from uuid import UUID

import httpx
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import get_settings
from quorum.domain.approval import AUTOPILOT_SOURCE
from quorum.domain.enums import AlertType
from quorum.domain.models import AlertEvent, AnalysisRun
from quorum.infra.db import set_org_context
from quorum.repositories.alert import AlertRepository
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.watchlist import WatchlistRepository

logger = logging.getLogger(__name__)

_CONVICTION_SHIFT_THRESHOLD = 0.15
# Strong references so fire-and-forget webhook tasks are not garbage-collected mid-flight.
_PENDING_NOTIFICATIONS: set[asyncio.Task] = set()
_PM_AGENTS = frozenset({"portfolio_manager", "pm"})


class AlertService:
    def __init__(
        self,
        alert_repo: AlertRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
        claim_repo: ClaimRepository | None = None,
        watchlist_repo: WatchlistRepository | None = None,
    ) -> None:
        self._alert_repo = alert_repo or AlertRepository()
        self._run_repo = run_repo or AnalysisRunRepository()
        self._claim_repo = claim_repo or ClaimRepository()
        self._watchlist_repo = watchlist_repo or WatchlistRepository()

    async def list_alerts(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        unacknowledged_only: bool = False,
        limit: int = 50,
    ) -> list[AlertEvent]:
        await set_org_context(session, org_id)
        return await self._alert_repo.list_for_org(
            session,
            org_id,
            unacknowledged_only=unacknowledged_only,
            limit=limit,
        )

    async def acknowledge(
        self,
        session: AsyncSession,
        org_id: UUID,
        alert_id: UUID,
    ) -> AlertEvent | None:
        await set_org_context(session, org_id)
        row = await self._alert_repo.get_by_id(session, alert_id, org_id=org_id)
        if row is None or row.org_id != org_id:
            return None
        return await self._alert_repo.acknowledge(session, alert_id, org_id=org_id)

    async def check_thesis_changed(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        watchlist_item_id: UUID,
        new_run_id: UUID,
    ) -> AlertEvent | None:
        """Emit thesis_changed alert when conviction or PM stance shifts vs prior run."""
        await set_org_context(session, org_id)

        item = await self._watchlist_repo.get_item_by_id(session, watchlist_item_id, org_id=org_id)
        if item is None or item.org_id != org_id:
            return None

        new_run = await self._run_repo.get_by_id(session, new_run_id, org_id=org_id)
        if new_run is None or new_run.org_id != org_id or new_run.status != "completed":
            return None

        prior_run = await self._run_repo.get_latest_completed_for_ticker(
            session,
            org_id,
            new_run.ticker_symbol,
            exclude_run_id=new_run_id,
        )
        if prior_run is None:
            return None

        changes: list[str] = []
        if _conviction_shifted(prior_run, new_run):
            changes.append(
                f"conviction {prior_run.conviction:.2f} → {new_run.conviction:.2f}"
                if prior_run.conviction is not None and new_run.conviction is not None
                else "conviction changed"
            )

        prior_stance = await self._dominant_pm_stance(
            session, prior_run.id, org_id=prior_run.org_id
        )
        new_stance = await self._dominant_pm_stance(session, new_run.id, org_id=new_run.org_id)
        if prior_stance and new_stance and prior_stance != new_stance:
            changes.append(f"stance {prior_stance} → {new_stance}")

        if not changes:
            return None

        message = (
            f"Thesis changed for {new_run.ticker_symbol}: "
            + "; ".join(changes)
            + f" (run {new_run_id})"
        )
        return await self._alert_repo.create(
            session,
            org_id=org_id,
            watchlist_item_id=watchlist_item_id,
            analysis_run_id=new_run_id,
            alert_type=AlertType.THESIS_CHANGED,
            message=message,
        )

    async def check_after_finalize(
        self,
        session: AsyncSession,
        org_id: UUID,
        run: AnalysisRun,
    ) -> AlertEvent | None:
        """Thesis-change check for a run that has just been finalised (QA D9).

        Only autopilot runs carry a watchlist item. The alert row is written in the
        caller's transaction; the webhook fires only once that transaction commits.
        """
        if run.source != AUTOPILOT_SOURCE:
            return None
        raw_item_id = (run.config or {}).get("watchlist_item_id")
        if not raw_item_id:
            return None
        try:
            item_id = UUID(str(raw_item_id))
        except ValueError:
            logger.warning("run %s has a malformed watchlist_item_id", run.id)
            return None
        alert = await self.check_thesis_changed(
            session, org_id, watchlist_item_id=item_id, new_run_id=run.id
        )
        if alert is not None:
            logger.info(
                "thesis_changed alert created",
                extra={"org_id": str(org_id), "run_id": str(run.id), "alert_id": str(alert.id)},
            )
            self._notify_after_commit(session, alert)
        return alert

    def _notify_after_commit(self, session: AsyncSession, alert: AlertEvent) -> None:
        """Deliver the webhook only if the alert row is actually committed."""
        loop = asyncio.get_running_loop()
        payload_alert = alert

        def _fire(_sync_session) -> None:
            task = loop.create_task(self.notify_thesis_changed(payload_alert))
            _PENDING_NOTIFICATIONS.add(task)
            task.add_done_callback(_PENDING_NOTIFICATIONS.discard)

        event.listen(session.sync_session, "after_commit", _fire, once=True)

    async def notify_thesis_changed(self, alert_event: AlertEvent) -> None:
        """Deliver thesis_changed alert via webhook when configured; otherwise log only."""
        payload = {
            "alert_id": str(alert_event.id),
            "org_id": str(alert_event.org_id),
            "watchlist_item_id": str(alert_event.watchlist_item_id),
            "analysis_run_id": str(alert_event.analysis_run_id),
            "alert_type": alert_event.alert_type,
            "message": alert_event.message,
            "created_at": alert_event.created_at.isoformat(),
        }
        settings = get_settings()
        webhook_url = settings.alert_webhook_url
        if not webhook_url:
            logger.info(
                "thesis_changed alert (no ALERT_WEBHOOK_URL): %s",
                alert_event.message,
                extra={"alert_id": str(alert_event.id), "org_id": str(alert_event.org_id)},
            )
            return

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(webhook_url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError:
            logger.exception(
                "thesis_changed webhook delivery failed alert_id=%s",
                alert_event.id,
            )
            return

        logger.info(
            "thesis_changed webhook delivered",
            extra={"alert_id": str(alert_event.id), "org_id": str(alert_event.org_id)},
        )

    async def _dominant_pm_stance(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> str | None:
        claims = await self._claim_repo.list_by_run(session, run_id, org_id=org_id)
        pm_claims = [c for c in claims if c.agent.lower() in _PM_AGENTS]
        if not pm_claims:
            pm_claims = claims
        if not pm_claims:
            return None
        best = max(pm_claims, key=lambda c: c.confidence)
        return best.stance


def _conviction_shifted(prior: AnalysisRun, new: AnalysisRun) -> bool:
    if prior.conviction is None or new.conviction is None:
        return False
    delta = abs(new.conviction - prior.conviction)
    if delta >= _CONVICTION_SHIFT_THRESHOLD:
        return True
    prior_sign = _sign(prior.conviction)
    new_sign = _sign(new.conviction)
    return prior_sign != 0 and new_sign != 0 and prior_sign != new_sign


def _sign(value: float) -> int:
    if value > 0.05:
        return 1
    if value < -0.05:
        return -1
    return 0
