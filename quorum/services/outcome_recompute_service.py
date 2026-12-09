"""Re-measure and re-score stored outcomes (QA defect D1 remediation).

Outcomes written before the NaN fix may hold a NaN return or a MISS that was
really "no data". This service re-measures each stored outcome from
price_series (NaN closes are now skipped), re-scores it with the single
outcome_scoring rule, and reports the difference. ``apply`` writes the new
measurement and one audit-log entry per changed decision.

Plans are pure data, so callers can print a dry run without writing anything.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.benchmarks import benchmark_for
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.outcome_scoring import (
    STUB_RETURNS_SOURCE,
    OutcomeMeasurement,
    OutcomeResult,
    UnscoredReason,
    finite_or_none,
    is_finite,
    score_outcome,
    stored_result,
)
from quorum.infra.db import set_org_context
from quorum.repositories.market_data import MarketDataRepository
from quorum.repositories.organization import OrganizationRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.services.audit_service import AuditService
from quorum.services.memory_service import resolve_return

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OutcomeRecomputePlan:
    outcome_id: UUID
    decision_id: UUID
    ticker: str
    action: str
    horizon: str
    measured_at: datetime
    old_realized: float | None
    old_benchmark: float | None
    old_benchmark_symbol: str | None
    old_returns_source: str | None
    old_result: OutcomeResult
    old_reason: UnscoredReason | None
    old_was_correct: bool
    new: OutcomeMeasurement
    new_result: OutcomeResult
    new_reason: UnscoredReason | None

    @property
    def changed(self) -> bool:
        return (
            finite_or_none(self.old_realized) != self.new.realized_return
            or finite_or_none(self.old_benchmark) != self.new.benchmark_return
            or self.old_benchmark_symbol != self.new.benchmark_symbol
            or self.old_returns_source != self.new.returns_source
            or self.old_was_correct != self.new.was_correct
        )

    @property
    def result_changed(self) -> bool:
        return (self.old_result, self.old_reason) != (self.new_result, self.new_reason)

    @property
    def actionable(self) -> bool:
        """Repair only — never overwrite a real measurement.

        Applied when the stored row holds a non-finite return (the NaN defect), or
        when stub returns can now be replaced with price_series data. A finite
        price_series row is left alone even if today's data differs (for example
        the window's prices are no longer stored, which would downgrade it to stub).
        """
        if not self.changed:
            return False
        stored_non_finite = not (is_finite(self.old_realized) and is_finite(self.old_benchmark))
        stub_upgrade = (
            self.old_returns_source == STUB_RETURNS_SOURCE
            and self.new.returns_source != STUB_RETURNS_SOURCE
        )
        return stored_non_finite or stub_upgrade

    @property
    def effective_result(self) -> tuple[OutcomeResult, UnscoredReason | None]:
        """What the journal shows after ``apply``."""
        if self.actionable:
            return self.new_result, self.new_reason
        return self.old_result, self.old_reason


class OutcomeRecomputeService:
    def __init__(
        self,
        *,
        outcome_repo: OutcomeRepository | None = None,
        market_repo: MarketDataRepository | None = None,
        org_repo: OrganizationRepository | None = None,
        audit_service: AuditService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._outcome_repo = outcome_repo or OutcomeRepository()
        self._market_repo = market_repo or MarketDataRepository()
        self._org_repo = org_repo or OrganizationRepository()
        self._audit = audit_service or AuditService()
        self._settings = settings

    async def list_active_org_ids(self, session: AsyncSession) -> list[UUID]:
        return await self._org_repo.list_active_ids(session)

    async def plan(self, session: AsyncSession, org_id: UUID) -> list[OutcomeRecomputePlan]:
        """Re-measure every stored outcome for the org. Writes nothing."""
        await set_org_context(session, org_id)
        settings = self._settings or get_settings()
        plans: list[OutcomeRecomputePlan] = []
        for outcome, decision in await self._outcome_repo.list_with_decisions(session, org_id):
            decided = decision.decided_at.date()
            symbol = benchmark_for(decision.ticker, default=settings.DEFAULT_BENCHMARK)
            realized_raw, *_ = await self._market_repo.compute_horizon_return(
                session, org_id, decision.ticker, decided, outcome.horizon
            )
            benchmark_raw, *_ = await self._market_repo.compute_horizon_return(
                session, org_id, symbol, decided, outcome.horizon
            )
            realized, realized_src = resolve_return(
                realized_raw, decision.ticker, outcome.horizon, kind="realized"
            )
            benchmark, benchmark_src = resolve_return(
                benchmark_raw, symbol, outcome.horizon, kind="benchmark"
            )
            source = "stub" if "stub" in (realized_src, benchmark_src) else "price_series"
            result = score_outcome(decision.action, realized, benchmark)
            new = OutcomeMeasurement(
                horizon=outcome.horizon,
                realized_return=realized,
                benchmark_return=benchmark,
                benchmark_symbol=symbol,
                returns_source=source,
                was_correct=result is OutcomeResult.CORRECT,
            )
            old_result, old_reason = stored_result(
                realized=outcome.realized_return,
                benchmark=outcome.benchmark_return,
                returns_source=outcome.returns_source,
                was_correct=bool(outcome.was_correct),
            )
            new_result, new_reason = stored_result(
                realized=new.realized_return,
                benchmark=new.benchmark_return,
                returns_source=new.returns_source,
                was_correct=new.was_correct,
            )
            plans.append(
                OutcomeRecomputePlan(
                    outcome_id=outcome.id,
                    decision_id=decision.id,
                    ticker=decision.ticker,
                    action=decision.action,
                    horizon=outcome.horizon,
                    measured_at=outcome.measured_at,
                    old_realized=outcome.realized_return,
                    old_benchmark=outcome.benchmark_return,
                    old_benchmark_symbol=outcome.benchmark_symbol,
                    old_returns_source=outcome.returns_source,
                    old_result=old_result,
                    old_reason=old_reason,
                    old_was_correct=bool(outcome.was_correct),
                    new=new,
                    new_result=new_result,
                    new_reason=new_reason,
                )
            )
        return plans

    async def apply(
        self,
        session: AsyncSession,
        org_id: UUID,
        plans: list[OutcomeRecomputePlan],
    ) -> int:
        """Write actionable repairs and audit each decision. Caller commits."""
        await set_org_context(session, org_id)
        rows = {
            outcome.id: outcome
            for outcome, _decision in await self._outcome_repo.list_with_decisions(session, org_id)
        }
        changed = [p for p in plans if p.actionable and p.outcome_id in rows]
        by_decision: dict[UUID, list[OutcomeRecomputePlan]] = {}
        for plan in changed:
            await self._outcome_repo.update_measurement(
                session,
                rows[plan.outcome_id],
                realized_return=plan.new.realized_return,
                benchmark_return=plan.new.benchmark_return,
                benchmark_symbol=plan.new.benchmark_symbol,
                returns_source=plan.new.returns_source,
                was_correct=plan.new.was_correct,
            )
            by_decision.setdefault(plan.decision_id, []).append(plan)
        for decision_id, items in by_decision.items():
            await self._audit.record(
                session,
                org_id,
                AuditAction.OUTCOMES_RECOMPUTED,
                AuditResourceType.DECISION,
                resource_id=decision_id,
                metadata={
                    "reason": "QA D1: non-finite benchmark / NaN price bars",
                    "outcomes": [
                        {
                            "outcome_id": str(p.outcome_id),
                            "horizon": p.horizon,
                            "old": {
                                "realized_return": finite_or_none(p.old_realized),
                                "benchmark_return": finite_or_none(p.old_benchmark),
                                "benchmark_symbol": p.old_benchmark_symbol,
                                "returns_source": p.old_returns_source,
                                "result": p.old_result.value,
                            },
                            "new": {
                                "realized_return": p.new.realized_return,
                                "benchmark_return": p.new.benchmark_return,
                                "benchmark_symbol": p.new.benchmark_symbol,
                                "returns_source": p.new.returns_source,
                                "result": p.new_result.value,
                            },
                        }
                        for p in items
                    ],
                },
            )
        logger.info(
            "outcomes recomputed org=%s changed=%d decisions=%d",
            org_id,
            len(changed),
            len(by_decision),
        )
        return len(changed)
