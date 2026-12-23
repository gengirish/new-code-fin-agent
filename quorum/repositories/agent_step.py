from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AgentStep


class AgentStepRepository:
    async def append_step(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        analysis_run_id: UUID,
        agent_name: str,
        step_order: int,
        output: dict,
        status: str = "completed",
    ) -> AgentStep:
        now = datetime.now(UTC)
        step = AgentStep(
            org_id=org_id,
            analysis_run_id=analysis_run_id,
            agent_name=agent_name,
            step_order=step_order,
            status=status,
            output=output,
            started_at=now,
            completed_at=now,
        )
        session.add(step)
        await session.flush()
        return step

    async def list_by_run(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> list[AgentStep]:
        result = await session.execute(
            select(AgentStep)
            .where(AgentStep.analysis_run_id == run_id, AgentStep.org_id == org_id)
            .order_by(AgentStep.step_order)
        )
        return list(result.scalars().all())

    async def latest_outputs(
        self,
        session: AsyncSession,
        run_id: UUID,
        agent_names: tuple[str, ...],
        *,
        org_id: UUID,
    ) -> dict[str, dict]:
        """Output of the last completed step for each named agent in a run."""
        result = await session.execute(
            select(AgentStep.agent_name, AgentStep.output)
            .where(
                AgentStep.analysis_run_id == run_id,
                AgentStep.org_id == org_id,
                AgentStep.agent_name.in_(agent_names),
            )
            .order_by(AgentStep.step_order)
        )
        latest: dict[str, dict] = {}
        for agent_name, output in result.all():
            if isinstance(output, dict):
                latest[agent_name] = output
        return latest
