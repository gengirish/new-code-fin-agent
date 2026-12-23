from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import DebateTranscript


class DebateRepository:
    async def append_transcript(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        analysis_run_id: UUID,
        debate_type: str,
        round: int,
        speaker: str,
        content: str,
    ) -> DebateTranscript:
        row = DebateTranscript(
            org_id=org_id,
            analysis_run_id=analysis_run_id,
            debate_type=debate_type,
            round=round,
            speaker=speaker,
            content=content,
        )
        session.add(row)
        await session.flush()
        return row

    async def list_by_run(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> list[DebateTranscript]:
        result = await session.execute(
            select(DebateTranscript)
            .where(
                DebateTranscript.analysis_run_id == run_id,
                DebateTranscript.org_id == org_id,
            )
            .order_by(DebateTranscript.round, DebateTranscript.speaker)
        )
        return list(result.scalars().all())
