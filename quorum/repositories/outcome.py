from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Decision, Outcome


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

    async def list_by_decision(self, session: AsyncSession, decision_id: UUID) -> list[Outcome]:
        result = await session.execute(
            select(Outcome).where(Outcome.decision_id == decision_id).order_by(Outcome.horizon)
        )
        return list(result.scalars().all())

    async def get_by_decision_and_horizon(
        self,
        session: AsyncSession,
        decision_id: UUID,
        horizon: str,
    ) -> Outcome | None:
        result = await session.execute(
            select(Outcome).where(
                Outcome.decision_id == decision_id,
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
    ) -> list[Outcome]:
        result = await session.execute(
            select(Outcome)
            .where(Outcome.org_id == org_id)
            .order_by(Outcome.measured_at.desc())
            .limit(limit)
        )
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

    async def calibration_stats(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> dict[str, float | int | dict[str, float]]:
        from sqlalchemy import case, func

        total = func.count(Outcome.id)
        correct = func.sum(case((Outcome.was_correct.is_(True), 1), else_=0))

        overall = await session.execute(
            select(total.label("total"), correct.label("correct")).where(Outcome.org_id == org_id)
        )
        overall_row = overall.one()
        total_count = int(overall_row.total or 0)
        correct_count = int(overall_row.correct or 0)

        by_horizon_result = await session.execute(
            select(
                Outcome.horizon,
                total.label("total"),
                correct.label("correct"),
            )
            .where(Outcome.org_id == org_id)
            .group_by(Outcome.horizon)
        )
        by_horizon: dict[str, float] = {}
        for horizon, h_total, h_correct in by_horizon_result.all():
            h_total_int = int(h_total or 0)
            h_correct_int = int(h_correct or 0)
            by_horizon[str(horizon)] = round(h_correct_int / h_total_int, 4) if h_total_int else 0.0

        return {
            "total_outcomes": total_count,
            "correct_outcomes": correct_count,
            "hit_rate": round(correct_count / total_count, 4) if total_count else 0.0,
            "by_horizon": by_horizon,
        }
