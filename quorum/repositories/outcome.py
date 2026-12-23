from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.approval import MACHINE_APPROVED_SOURCES
from quorum.domain.models import Decision, Outcome
from quorum.domain.outcome_scoring import horizon_sort_key


class OutcomeRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        decision_id: UUID,
        horizon: str,
        realized_return: float,
        benchmark_return: float,
        was_correct: bool,
        benchmark_symbol: str | None = None,
        returns_source: str | None = None,
        measured_at: datetime | None = None,
    ) -> Outcome:
        from datetime import UTC

        row = Outcome(
            org_id=org_id,
            decision_id=decision_id,
            horizon=horizon,
            realized_return=realized_return,
            benchmark_return=benchmark_return,
            benchmark_symbol=benchmark_symbol,
            returns_source=returns_source,
            was_correct=was_correct,
            measured_at=measured_at or datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        return row

    async def list_by_decision(
        self, session: AsyncSession, decision_id: UUID, *, org_id: UUID
    ) -> list[Outcome]:
        """Outcomes in horizon duration order (1w, 1m, 3m) — not string order."""
        result = await session.execute(
            select(Outcome).where(Outcome.decision_id == decision_id, Outcome.org_id == org_id)
        )
        return sorted(result.scalars().all(), key=lambda o: horizon_sort_key(o.horizon))

    async def get_by_decision_and_horizon(
        self,
        session: AsyncSession,
        decision_id: UUID,
        horizon: str,
        *,
        org_id: UUID,
    ) -> Outcome | None:
        result = await session.execute(
            select(Outcome).where(
                Outcome.decision_id == decision_id,
                Outcome.org_id == org_id,
                Outcome.horizon == horizon,
            )
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 500,
        cohort: str | None = None,
    ) -> list[Outcome]:
        """Outcomes, newest first; ``cohort`` as in :meth:`calibration_stats`, or all."""
        query = select(Outcome).where(Outcome.org_id == org_id)
        if cohort is not None:
            query = query.join(Decision, Decision.id == Outcome.decision_id).where(
                _cohort_filter(cohort)
            )
        result = await session.execute(query.order_by(Outcome.measured_at.desc()).limit(limit))
        return list(result.scalars().all())

    async def list_unlabeled_with_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> list[tuple[Outcome, str]]:
        """Outcomes with no ``returns_source`` yet, paired with their decision's ticker."""
        result = await session.execute(
            select(Outcome, Decision.ticker)
            .join(Decision, Outcome.decision_id == Decision.id)
            .where(Outcome.org_id == org_id, Outcome.returns_source.is_(None))
        )
        return [(row[0], str(row[1])) for row in result.all()]

    async def set_returns_source(
        self, session: AsyncSession, outcome: Outcome, source: str
    ) -> None:
        outcome.returns_source = source
        await session.flush()

    async def list_with_decisions(
        self, session: AsyncSession, org_id: UUID
    ) -> list[tuple[Outcome, Decision]]:
        """Every outcome for the org paired with its decision (for recompute)."""
        result = await session.execute(
            select(Outcome, Decision)
            .join(Decision, Outcome.decision_id == Decision.id)
            .where(Outcome.org_id == org_id)
            .order_by(Decision.decided_at, Outcome.decision_id)
        )
        rows = [(row[0], row[1]) for row in result.all()]
        return sorted(
            rows, key=lambda r: (r[1].decided_at, str(r[1].id), horizon_sort_key(r[0].horizon))
        )

    async def update_measurement(
        self,
        session: AsyncSession,
        outcome: Outcome,
        *,
        realized_return: float,
        benchmark_return: float,
        benchmark_symbol: str | None,
        returns_source: str,
        was_correct: bool,
    ) -> Outcome:
        outcome.realized_return = realized_return
        outcome.benchmark_return = benchmark_return
        outcome.benchmark_symbol = benchmark_symbol
        outcome.returns_source = returns_source
        outcome.was_correct = was_correct
        await session.flush()
        return outcome

    async def calibration_stats(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        cohort: str = "reviewed",
    ) -> dict[str, float | int | None | dict[str, float]]:
        """Hit rates over *scored* outcomes only, for one approval cohort.

        Stub-sourced outcomes and outcomes with a non-finite return are UNSCORED
        (see quorum.domain.outcome_scoring) and excluded from every numerator and
        denominator. ``hit_rate`` is None when nothing has been scored yet.

        ``cohort="reviewed"`` (the org's calibration) leaves out decisions no human
        approved; ``cohort="auto_approved"`` is exactly those (QA D9).
        """
        from sqlalchemy import and_, case, func, or_

        non_finite = (float("nan"), float("inf"), float("-inf"))
        scored = and_(
            or_(Outcome.returns_source.is_(None), Outcome.returns_source != "stub"),
            Outcome.realized_return.not_in(non_finite),
            Outcome.benchmark_return.not_in(non_finite),
        )
        total = func.count(Outcome.id)
        scored_count = func.sum(case((scored, 1), else_=0))
        correct = func.sum(case((and_(scored, Outcome.was_correct.is_(True)), 1), else_=0))

        overall_row = (
            await session.execute(
                select(
                    total.label("total"),
                    scored_count.label("scored"),
                    correct.label("correct"),
                )
                .join(Decision, Decision.id == Outcome.decision_id)
                .where(Outcome.org_id == org_id, _cohort_filter(cohort))
            )
        ).one()
        total_count = int(overall_row.total or 0)
        scored_total = int(overall_row.scored or 0)
        correct_count = int(overall_row.correct or 0)

        by_horizon_result = await session.execute(
            select(Outcome.horizon, scored_count.label("scored"), correct.label("correct"))
            .join(Decision, Decision.id == Outcome.decision_id)
            .where(Outcome.org_id == org_id, _cohort_filter(cohort))
            .group_by(Outcome.horizon)
        )
        by_horizon: dict[str, float] = {}
        rows = sorted(by_horizon_result.all(), key=lambda row: horizon_sort_key(str(row[0])))
        for horizon, h_scored, h_correct in rows:
            h_scored_int = int(h_scored or 0)
            if h_scored_int:
                by_horizon[str(horizon)] = round(int(h_correct or 0) / h_scored_int, 4)

        return {
            "total_outcomes": total_count,
            "scored_outcomes": scored_total,
            "unscored_outcomes": total_count - scored_total,
            "correct_outcomes": correct_count,
            "hit_rate": round(correct_count / scored_total, 4) if scored_total else None,
            "by_horizon": by_horizon,
        }


def _cohort_filter(cohort: str):
    machine = Decision.finalization_source.in_(sorted(MACHINE_APPROVED_SOURCES))
    if cohort == "auto_approved":
        return machine
    if cohort == "reviewed":
        return or_(Decision.finalization_source.is_(None), ~machine)
    msg = f"unknown calibration cohort {cohort!r}"
    raise ValueError(msg)
