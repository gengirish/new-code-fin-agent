"""Full bull and bear cases for a journal decision (QA D4).

Decisions approved through HITL stored a 500-character slice of
"Bull case: … Bear case: …". The full debate theses are still in the run's
agent_steps, so the journal reads them from there: no backfill, no migration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.thesis_text import split_debate_thesis
from quorum.repositories.agent_step import AgentStepRepository

_BULL = "bull_researcher"
_BEAR = "bear_researcher"


@dataclass(frozen=True)
class DebateCases:
    bull_case: str | None
    bear_case: str | None


def _text(output: dict[str, Any] | None, key: str) -> str | None:
    value = (output or {}).get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


async def load_debate_cases(
    session: AsyncSession,
    decision: Any,
    *,
    step_repo: AgentStepRepository | None = None,
) -> DebateCases:
    repo = step_repo or AgentStepRepository()
    run_id = getattr(decision, "analysis_run_id", None)
    org_id = getattr(decision, "org_id", None)
    outputs = (
        await repo.latest_outputs(session, run_id, (_BULL, _BEAR), org_id=org_id)
        if run_id and org_id
        else {}
    )
    bull = _text(outputs.get(_BULL), "bull_thesis")
    bear = _text(outputs.get(_BEAR), "bear_thesis")
    if bull is None and bear is None:
        # No stored steps: fall back to splitting the stored thesis itself.
        split = split_debate_thesis(getattr(decision, "thesis_summary", None))
        if split is not None:
            bull, bear = split
    return DebateCases(bull_case=bull, bear_case=bear)
