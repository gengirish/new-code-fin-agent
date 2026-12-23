from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Lesson, Outcome


def known_by_filter(as_of: date) -> ColumnElement[bool]:
    """Restrict lessons to those whose outcome was already measured by ``as_of``.

    A lesson only exists once its decision's outcomes have been measured, so the
    date it became knowable is the latest ``outcomes.measured_at`` for that
    decision — not the lesson row's ``created_at``, which in a backtest is
    simply "now" and would exclude every legitimate lesson. The bound is
    half-open at midnight after ``as_of`` so the as-of day itself counts. A
    lesson with no measured outcome is excluded: we cannot prove it was known.
    """
    cutoff = datetime.combine(as_of + timedelta(days=1), time.min, tzinfo=UTC)
    resolved = (
        select(Outcome.decision_id)
        .group_by(Outcome.decision_id)
        .having(func.max(Outcome.measured_at) < cutoff)
    )
    return Lesson.decision_id.in_(resolved)


class LessonRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        decision_id: UUID,
        text: str,
        embedding: list[float] | None = None,
        embedding_source: str | None = None,
    ) -> Lesson:
        row = Lesson(
            org_id=org_id,
            decision_id=decision_id,
            text=text,
            embedding=embedding,
            embedding_source=embedding_source,
        )
        session.add(row)
        await session.flush()
        return row

    async def list_unlabeled(self, session: AsyncSession, org_id: UUID) -> list[Lesson]:
        """Lessons with no ``embedding_source`` yet (rows written before migration 010)."""
        result = await session.execute(
            select(Lesson).where(Lesson.org_id == org_id, Lesson.embedding_source.is_(None))
        )
        return list(result.scalars().all())

    async def set_embedding_source(
        self, session: AsyncSession, lesson: Lesson, source: str
    ) -> None:
        lesson.embedding_source = source
        await session.flush()

    async def get_by_decision(
        self, session: AsyncSession, decision_id: UUID, *, org_id: UUID
    ) -> Lesson | None:
        result = await session.execute(
            select(Lesson)
            .where(Lesson.decision_id == decision_id, Lesson.org_id == org_id)
            .order_by(Lesson.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def search_similar(
        self,
        session: AsyncSession,
        org_id: UUID,
        query_embedding: list[float],
        *,
        limit: int = 5,
        as_of: date | None = None,
    ) -> list[Lesson]:
        scored = await self.search_similar_with_scores(
            session, org_id, query_embedding, limit=limit, as_of=as_of
        )
        return [lesson for lesson, _score in scored]

    async def search_similar_with_scores(
        self,
        session: AsyncSession,
        org_id: UUID,
        query_embedding: list[float],
        *,
        limit: int = 5,
        as_of: date | None = None,
    ) -> list[tuple[Lesson, float]]:
        distance_expr = Lesson.embedding.cosine_distance(query_embedding)
        stmt = select(Lesson, distance_expr.label("distance")).where(
            Lesson.org_id == org_id, Lesson.embedding.isnot(None)
        )
        if as_of is not None:
            stmt = stmt.where(known_by_filter(as_of))
        result = await session.execute(stmt.order_by(distance_expr).limit(limit))
        rows: list[tuple[Lesson, float]] = []
        for lesson, distance in result.all():
            similarity = round(max(0.0, 1.0 - float(distance)), 4)
            rows.append((lesson, similarity))
        return rows

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 100,
        as_of: date | None = None,
    ) -> list[Lesson]:
        stmt = select(Lesson).where(Lesson.org_id == org_id)
        if as_of is not None:
            stmt = stmt.where(known_by_filter(as_of))
        result = await session.execute(stmt.order_by(Lesson.created_at.desc()).limit(limit))
        return list(result.scalars().all())
