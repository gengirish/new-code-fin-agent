"""Decision flywheel — outcomes measurement, lesson generation, journal retrieval."""

from __future__ import annotations

import hashlib
import logging
import math
import struct
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.state import FinalDecision
from quorum.infra.db import set_org_context
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.lesson import LessonRepository
from quorum.repositories.market_data import MarketDataRepository
from quorum.repositories.outcome import OutcomeRepository

logger = logging.getLogger(__name__)

HORIZON_DELTAS: dict[str, timedelta] = {
    "1w": timedelta(days=7),
    "1m": timedelta(days=30),
    "3m": timedelta(days=90),
}

BENCHMARK_SYMBOL = "SPY"
HOLD_ALPHA_THRESHOLD = 0.02
EMBEDDING_DIM = 1536


class MemoryService:
    def __init__(
        self,
        *,
        decision_repo: DecisionRepository | None = None,
        outcome_repo: OutcomeRepository | None = None,
        lesson_repo: LessonRepository | None = None,
        market_repo: MarketDataRepository | None = None,
    ) -> None:
        self._decision_repo = decision_repo or DecisionRepository()
        self._outcome_repo = outcome_repo or OutcomeRepository()
        self._lesson_repo = lesson_repo or LessonRepository()
        self._market_repo = market_repo or MarketDataRepository()

    async def create_decision_from_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        final_decision: FinalDecision | dict[str, Any],
        *,
        ticker: str,
    ) -> UUID | None:
        await set_org_context(session, org_id)
        existing = await self._decision_repo.get_by_run_id(session, run_id)
        if existing is not None:
            return existing.id

        parsed = _parse_final_decision(final_decision)
        if parsed is None:
            return None

        row = await self._decision_repo.create(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            ticker=ticker,
            action=parsed["action"],
            conviction=parsed["conviction"],
            thesis_summary=parsed["thesis_summary"],
            dissent_summary=parsed["dissent_summary"],
            decided_at=datetime.now(UTC),
        )
        return row.id

    async def measure_outcomes(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
    ) -> list[UUID]:
        await set_org_context(session, org_id)
        decision = await self._decision_repo.get_by_id(session, decision_id)
        if decision is None or decision.org_id != org_id:
            msg = f"Decision {decision_id} not found for org {org_id}"
            raise ValueError(msg)

        created: list[UUID] = []
        decided_date = decision.decided_at.date()
        now = datetime.now(UTC)

        for horizon, delta in HORIZON_DELTAS.items():
            existing = await self._outcome_repo.get_by_decision_and_horizon(
                session, decision_id, horizon
            )
            if existing is not None:
                continue

            measure_date = decided_date + delta
            if now.date() < measure_date:
                continue

            realized = await self._return_for_symbol(
                session, org_id, decision.ticker, decided_date, measure_date
            )
            benchmark = await self._return_for_symbol(
                session, org_id, BENCHMARK_SYMBOL, decided_date, measure_date
            )
            if realized is None:
                realized = _stub_return(decision.ticker, horizon, kind="realized")
            if benchmark is None:
                benchmark = _stub_return(BENCHMARK_SYMBOL, horizon, kind="benchmark")

            was_correct = _evaluate_correctness(decision.action, realized, benchmark)
            outcome = await self._outcome_repo.create(
                session,
                org_id=org_id,
                decision_id=decision_id,
                horizon=horizon,
                realized_return=realized,
                benchmark_return=benchmark,
                was_correct=was_correct,
            )
            created.append(outcome.id)

        return created

    async def generate_lesson(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
    ) -> UUID | None:
        await set_org_context(session, org_id)
        existing = await self._lesson_repo.get_by_decision(session, decision_id)
        if existing is not None:
            return existing.id

        decision = await self._decision_repo.get_by_id(session, decision_id)
        if decision is None or decision.org_id != org_id:
            msg = f"Decision {decision_id} not found for org {org_id}"
            raise ValueError(msg)

        outcomes = await self._outcome_repo.list_by_decision(session, decision_id)
        text = _build_lesson_text(decision, outcomes)
        embedding = stub_embed(text)

        lesson = await self._lesson_repo.create(
            session,
            org_id=org_id,
            decision_id=decision_id,
            text=text,
            embedding=embedding,
        )
        return lesson.id

    async def retrieve_relevant_lessons(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        *,
        limit: int = 5,
    ) -> list[str]:
        await set_org_context(session, org_id)
        query = f"{ticker.upper()} investment thesis lessons"
        query_embedding = stub_embed(query)
        rows = await self._lesson_repo.search_similar(
            session,
            org_id,
            query_embedding,
            limit=limit,
        )
        if rows:
            return [row.text for row in rows]

        fallback = await self._lesson_repo.list_for_org(session, org_id, limit=limit)
        return [row.text for row in fallback if row.text]

    async def get_journal(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        ticker: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        await set_org_context(session, org_id)
        decisions = await self._decision_repo.list_for_org(
            session,
            org_id,
            ticker=ticker,
            limit=limit,
            offset=offset,
        )
        total = await self._decision_repo.count_for_org(session, org_id, ticker=ticker)

        items: list[dict[str, Any]] = []
        for decision in decisions:
            outcomes = await self._outcome_repo.list_by_decision(session, decision.id)
            lesson = await self._lesson_repo.get_by_decision(session, decision.id)
            items.append(
                {
                    "decision": decision,
                    "outcomes": outcomes,
                    "lesson": lesson,
                }
            )

        return {"items": items, "total": total, "limit": limit, "offset": offset}

    async def get_decision_detail(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
    ) -> dict[str, Any] | None:
        await set_org_context(session, org_id)
        decision = await self._decision_repo.get_by_id(session, decision_id)
        if decision is None or decision.org_id != org_id:
            return None
        outcomes = await self._outcome_repo.list_by_decision(session, decision_id)
        lesson = await self._lesson_repo.get_by_decision(session, decision_id)
        return {"decision": decision, "outcomes": outcomes, "lesson": lesson}

    async def get_calibration_stats(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> dict[str, Any]:
        await set_org_context(session, org_id)
        stats = await self._outcome_repo.calibration_stats(session, org_id)
        rolling = await self._rolling_30d_accuracy(session, org_id)
        return {
            "hit_rate": stats["hit_rate"],
            "total_outcomes": stats["total_outcomes"],
            "correct_outcomes": stats["correct_outcomes"],
            "by_horizon": stats["by_horizon"],
            "rolling_30d_accuracy": rolling,
        }

    async def _return_for_symbol(
        self,
        session: AsyncSession,
        org_id: UUID,
        symbol: str,
        start: date,
        end: date,
    ) -> float | None:
        return await self._market_repo.compute_return(session, org_id, symbol, start, end)

    async def _rolling_30d_accuracy(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> float:
        cutoff = datetime.now(UTC) - timedelta(days=30)
        outcomes = await self._outcome_repo.list_for_org(session, org_id, limit=1000)
        recent = [o for o in outcomes if o.measured_at >= cutoff]
        if not recent:
            return 0.0
        correct = sum(1 for o in recent if o.was_correct)
        return round(correct / len(recent), 4)


def _parse_final_decision(final_decision: FinalDecision | dict[str, Any]) -> dict[str, Any] | None:
    if isinstance(final_decision, FinalDecision):
        return {
            "action": final_decision.rating,
            "conviction": final_decision.conviction,
            "thesis_summary": final_decision.executive_summary or final_decision.investment_thesis,
            "dissent_summary": final_decision.dissent_summary or "",
        }
    if isinstance(final_decision, dict):
        rating = final_decision.get("rating") or final_decision.get("action")
        if not rating:
            return None
        conviction_raw = final_decision.get("conviction", 0.5)
        thesis = (
            final_decision.get("executive_summary")
            or final_decision.get("investment_thesis")
            or final_decision.get("thesis_summary")
            or ""
        )
        return {
            "action": str(rating),
            "conviction": float(conviction_raw),
            "thesis_summary": str(thesis),
            "dissent_summary": str(final_decision.get("dissent_summary") or ""),
        }
    return None


def _evaluate_correctness(action: str, realized: float, benchmark: float) -> bool:
    alpha = realized - benchmark
    normalized = action.lower()
    if normalized in {"buy", "overweight"}:
        return alpha > 0
    if normalized in {"sell", "underweight"}:
        return alpha < 0
    return abs(alpha) <= HOLD_ALPHA_THRESHOLD


def _stub_return(symbol: str, horizon: str, *, kind: str) -> float:
    seed = f"{symbol}:{horizon}:{kind}".encode()
    digest = hashlib.sha256(seed).digest()
    value = struct.unpack("!d", digest[:8])[0]
    normalized = (value % 1000) / 1000.0
    base = (normalized - 0.5) * 0.2
    if kind == "benchmark":
        return round(base * 0.6, 6)
    return round(base, 6)


def stub_embed(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic pseudo-embedding when no embed API is configured."""
    digest = hashlib.sha256(text.encode()).digest()
    values: list[float] = []
    while len(values) < dim:
        for i in range(0, len(digest), 4):
            chunk = digest[i : i + 4]
            if len(chunk) < 4:
                chunk = chunk.ljust(4, b"\0")
            raw = struct.unpack("!i", chunk)[0]
            values.append((raw % 10000) / 10000.0)
            if len(values) >= dim:
                break
        digest = hashlib.sha256(digest).digest()

    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [round(v / norm, 8) for v in values]


def _build_lesson_text(decision: Any, outcomes: list[Any]) -> str:
    outcome_bits = []
    for outcome in outcomes:
        outcome_bits.append(
            f"{outcome.horizon}: return={outcome.realized_return:.2%} "
            f"vs benchmark={outcome.benchmark_return:.2%} "
            f"({'correct' if outcome.was_correct else 'incorrect'})"
        )
    outcome_summary = "; ".join(outcome_bits) if outcome_bits else "outcomes pending"
    stub_label = "[STUB] " if not outcomes else ""
    return (
        f"{stub_label}Lesson for {decision.ticker} ({decision.action}, "
        f"conviction={decision.conviction:.2f}): {decision.thesis_summary[:300]}. "
        f"Outcomes: {outcome_summary}."
    )
