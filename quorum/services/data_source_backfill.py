"""Label outcome and lesson rows written before migration 010 with their data source.

Stub returns and stub embeddings are deterministic, so a legacy row can be classified
exactly by recomputing what the stub would have produced and comparing.
"""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.benchmarks import benchmark_for
from quorum.infra.db import set_org_context
from quorum.repositories.lesson import LessonRepository
from quorum.repositories.organization import OrganizationRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.services.embedding_service import stub_embed
from quorum.services.memory_service import _stub_return

logger = logging.getLogger(__name__)

_RETURN_TOLERANCE = 1e-9
# pgvector stores float32; stub_embed produces float64.
_EMBEDDING_TOLERANCE = 1e-5


def _matches_stub_return(value: float, symbol: str, horizon: str, kind: str) -> bool:
    return abs(float(value) - _stub_return(symbol, horizon, kind=kind)) <= _RETURN_TOLERANCE


def _is_stub_embedding(embedding: object, text: str) -> bool:
    stored = [float(v) for v in embedding]  # type: ignore[union-attr]
    expected = stub_embed(text, dim=len(stored))
    return all(abs(a - b) <= _EMBEDDING_TOLERANCE for a, b in zip(stored, expected, strict=True))


class DataSourceBackfillService:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        outcome_repo: OutcomeRepository | None = None,
        lesson_repo: LessonRepository | None = None,
        org_repo: OrganizationRepository | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._outcome_repo = outcome_repo or OutcomeRepository()
        self._lesson_repo = lesson_repo or LessonRepository()
        self._org_repo = org_repo or OrganizationRepository()

    async def list_org_ids(self, session: AsyncSession) -> list[UUID]:
        return await self._org_repo.list_active_ids(session)

    async def backfill_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        apply: bool = False,
    ) -> dict[str, int]:
        """Classify unlabeled rows for one org; write labels only when ``apply``."""
        await set_org_context(session, org_id)
        counts = {
            "outcomes_price_series": 0,
            "outcomes_stub": 0,
            "lessons_google": 0,
            "lessons_stub": 0,
            "lessons_no_embedding": 0,
        }

        for outcome, ticker in await self._outcome_repo.list_unlabeled_with_ticker(session, org_id):
            benchmark = outcome.benchmark_symbol or benchmark_for(
                ticker, default=self._settings.DEFAULT_BENCHMARK
            )
            stub = _matches_stub_return(
                outcome.realized_return, ticker, outcome.horizon, "realized"
            ) or _matches_stub_return(
                outcome.benchmark_return, benchmark, outcome.horizon, "benchmark"
            )
            source = "stub" if stub else "price_series"
            counts[f"outcomes_{source}"] += 1
            if apply:
                await self._outcome_repo.set_returns_source(session, outcome, source)

        for lesson in await self._lesson_repo.list_unlabeled(session, org_id):
            if lesson.embedding is None:
                counts["lessons_no_embedding"] += 1
                continue
            source = "stub" if _is_stub_embedding(lesson.embedding, lesson.text) else "google"
            counts[f"lessons_{source}"] += 1
            if apply:
                await self._lesson_repo.set_embedding_source(session, lesson, source)

        logger.info("backfill_data_sources org=%s apply=%s counts=%s", org_id, apply, counts)
        return counts
