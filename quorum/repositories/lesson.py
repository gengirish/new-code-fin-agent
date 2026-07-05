from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Lesson


class LessonRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        decision_id: UUID,
        text: str,
        embedding: list[float] | None = None,
    ) -> Lesson:
        row = Lesson(
            org_id=org_id,
            decision_id=decision_id,
            text=text,
            embedding=embedding,
        )
        session.add(row)
        await session.flush()
        return row

    async def get_by_decision(
        self, session: AsyncSession, decision_id: UUID
    ) -> Lesson | None:
        result = await session.execute(
            select(Lesson)
            .where(Lesson.decision_id == decision_id)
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
    ) -> list[Lesson]:
        distance = Lesson.embedding.cosine_distance(query_embedding)
        result = await session.execute(
            select(Lesson)
            .where(Lesson.org_id == org_id, Lesson.embedding.isnot(None))
            .order_by(distance)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 100,
    ) -> list[Lesson]:
        result = await session.execute(
            select(Lesson)
            .where(Lesson.org_id == org_id)
            .order_by(Lesson.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
