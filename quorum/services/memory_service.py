"""Decision flywheel — outcomes measurement, lesson generation, journal retrieval."""

from __future__ import annotations

import hashlib
import logging
import struct
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.state import FinalDecision
from quorum.config import Settings, get_settings
from quorum.domain.benchmarks import benchmark_for
from quorum.domain.models import Decision
from quorum.domain.outcome_scoring import (
    OutcomeMeasurement,
    OutcomeResult,
    UnscoredReason,
    finite_or_none,
    score_outcome,
    stored_result,
)
from quorum.domain.thesis_text import shorten
from quorum.infra.db import get_session_factory, set_org_context
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.lesson import LessonRepository
from quorum.repositories.market_data import MarketDataRepository
from quorum.repositories.organization import OrganizationRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.services.decision_debate import load_debate_cases
from quorum.services.embedding_service import EMBEDDING_DIM, embed_text

logger = logging.getLogger(__name__)

# Lessons are retrieved into PM prompts, so keep the thesis part bounded, but
# shorten on a word boundary with an ellipsis, never mid-word (QA D4).
LESSON_THESIS_CHARS = 400

HORIZON_DELTAS: dict[str, timedelta] = {
    "1w": timedelta(days=7),
    "1m": timedelta(days=30),
    "3m": timedelta(days=90),
}

BENCHMARK_SYMBOL = "SPY"
_UNSCORED_LABELS: dict[UnscoredReason, str] = {
    UnscoredReason.NO_BENCHMARK_DATA: "unscored: no benchmark data",
    UnscoredReason.NO_RETURN_DATA: "unscored: no return data",
    UnscoredReason.STUB_DATA: "unscored: stub data",
}


class MemoryService:
    def __init__(
        self,
        *,
        decision_repo: DecisionRepository | None = None,
        outcome_repo: OutcomeRepository | None = None,
        lesson_repo: LessonRepository | None = None,
        market_repo: MarketDataRepository | None = None,
        org_repo: OrganizationRepository | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._decision_repo = decision_repo or DecisionRepository()
        self._outcome_repo = outcome_repo or OutcomeRepository()
        self._lesson_repo = lesson_repo or LessonRepository()
        self._market_repo = market_repo or MarketDataRepository()
        self._org_repo = org_repo or OrganizationRepository()
        self._settings = settings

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
        existing = await self._decision_repo.get_by_run_id(session, run_id, org_id=org_id)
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
        decision = await self._decision_repo.get_by_id(session, decision_id, org_id=org_id)
        if decision is None or decision.org_id != org_id:
            msg = f"Decision {decision_id} not found for org {org_id}"
            raise ValueError(msg)

        created: list[UUID] = []
        decided_date = decision.decided_at.date()
        now = datetime.now(UTC)

        settings = self._settings or get_settings()
        benchmark_symbol = benchmark_for(decision.ticker, default=settings.DEFAULT_BENCHMARK)

        for horizon, delta in HORIZON_DELTAS.items():
            existing = await self._outcome_repo.get_by_decision_and_horizon(
                session, decision_id, horizon, org_id=org_id
            )
            if existing is not None:
                continue

            measure_date = decided_date + delta
            if now.date() < measure_date:
                continue

            realized_raw, realized_start, realized_end = await self._return_for_horizon(
                session, org_id, decision.ticker, decided_date, horizon
            )
            benchmark_raw, benchmark_start, benchmark_end = await self._return_for_horizon(
                session, org_id, benchmark_symbol, decided_date, horizon
            )
            realized, realized_source = resolve_return(
                realized_raw, decision.ticker, horizon, kind="realized"
            )
            benchmark, benchmark_source = resolve_return(
                benchmark_raw, benchmark_symbol, horizon, kind="benchmark"
            )
            stub_used = realized_source == "stub" or benchmark_source == "stub"

            if stub_used:
                logger.warning(
                    "[STUB OUTCOME] decision=%s horizon=%s ticker=%s "
                    "realized_source=%s benchmark_source=%s "
                    "window=%s..%s benchmark_window=%s..%s",
                    decision_id,
                    horizon,
                    decision.ticker,
                    realized_source,
                    benchmark_source,
                    realized_start,
                    realized_end,
                    benchmark_start,
                    benchmark_end,
                )
            else:
                logger.info(
                    "outcome from price_series decision=%s horizon=%s ticker=%s "
                    "realized=%.4f benchmark=%.4f window=%s..%s",
                    decision_id,
                    horizon,
                    decision.ticker,
                    realized,
                    benchmark,
                    realized_start,
                    realized_end,
                )

            result = score_outcome(decision.action, realized, benchmark)
            try:
                measurement = OutcomeMeasurement(
                    horizon=horizon,
                    realized_return=realized,
                    benchmark_return=benchmark,
                    benchmark_symbol=benchmark_symbol,
                    returns_source="stub" if stub_used else "price_series",
                    was_correct=result is OutcomeResult.CORRECT,
                )
            except ValueError:
                # Never persist a non-finite return: leave the horizon unmeasured so
                # the next run of the outcome job can retry once price data exists.
                logger.warning(
                    "outcome skipped, non-finite returns decision=%s horizon=%s "
                    "realized=%r benchmark=%r",
                    decision_id,
                    horizon,
                    realized,
                    benchmark,
                )
                continue
            outcome = await self._outcome_repo.create(
                session,
                org_id=org_id,
                decision_id=decision_id,
                **measurement.model_dump(),
            )
            created.append(outcome.id)

        return created

    async def find_due_decisions(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> list[Decision]:
        """Decisions with at least one horizon past due and not yet measured."""
        await set_org_context(session, org_id)
        decisions = await self._decision_repo.list_for_org(session, org_id, limit=10_000)
        today = datetime.now(UTC).date()
        due: list[Decision] = []
        for decision in decisions:
            decided_date = decision.decided_at.date()
            for horizon, delta in HORIZON_DELTAS.items():
                if today < decided_date + delta:
                    continue
                existing = await self._outcome_repo.get_by_decision_and_horizon(
                    session, decision.id, horizon, org_id=org_id
                )
                if existing is None:
                    due.append(decision)
                    break
        return due

    async def list_active_org_ids(self, session: AsyncSession) -> list[UUID]:
        """Ids of every active org — the fan-out set for the nightly/daily cron jobs."""
        return await self._org_repo.list_active_ids(session)

    async def enqueue_due_outcome_measurements(
        self,
        *,
        redis_url: str | None = None,
    ) -> dict[str, int]:
        """Find decisions needing outcome measurement and enqueue worker jobs."""
        settings = self._settings or get_settings()
        url = redis_url or settings.redis_url
        factory = get_session_factory(settings)

        async with factory() as session:
            org_ids = await self.list_active_org_ids(session)

        enqueued = 0
        pool = await create_pool(RedisSettings.from_dsn(url))
        try:
            for org_id in org_ids:
                async with factory() as session:
                    due = await self.find_due_decisions(session, org_id)
                    for decision in due:
                        await pool.enqueue_job(
                            "measure_outcomes_task",
                            str(decision.id),
                            str(org_id),
                        )
                        enqueued += 1
        finally:
            await pool.aclose()

        logger.info("enqueue_due_outcome_measurements enqueued %d jobs", enqueued)
        return {"enqueued": enqueued}

    async def generate_lesson(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
    ) -> UUID | None:
        await set_org_context(session, org_id)
        existing = await self._lesson_repo.get_by_decision(session, decision_id, org_id=org_id)
        if existing is not None:
            return existing.id

        decision = await self._decision_repo.get_by_id(session, decision_id, org_id=org_id)
        if decision is None or decision.org_id != org_id:
            msg = f"Decision {decision_id} not found for org {org_id}"
            raise ValueError(msg)

        outcomes = await self._outcome_repo.list_by_decision(session, decision_id, org_id=org_id)
        settings = self._settings or get_settings()
        benchmark_symbol = benchmark_for(decision.ticker, default=settings.DEFAULT_BENCHMARK)
        has_ticker_prices = await self._market_repo.has_price_data(session, org_id, decision.ticker)
        has_benchmark_prices = await self._market_repo.has_price_data(
            session, org_id, benchmark_symbol
        )
        returns_source = "price_series" if has_ticker_prices and has_benchmark_prices else "stub"
        text = _build_lesson_text(decision, outcomes, returns_source=returns_source)
        embedding, embed_source = await embed_text(text, settings=settings)
        if embed_source == "stub":
            logger.info(
                "generate_lesson stub embedding decision=%s returns_source=%s",
                decision_id,
                returns_source,
            )
        else:
            logger.info(
                "generate_lesson live embedding decision=%s source=%s returns_source=%s",
                decision_id,
                embed_source,
                returns_source,
            )

        lesson = await self._lesson_repo.create(
            session,
            org_id=org_id,
            decision_id=decision_id,
            text=text,
            embedding=embedding,
            embedding_source=embed_source,
        )
        return lesson.id

    async def retrieve_relevant_lessons(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        *,
        limit: int = 5,
        as_of: date | None = None,
    ) -> list[str]:
        """Lessons relevant to ``ticker``.

        ``as_of`` (a past-dated/backtest run) restricts results to lessons whose
        outcome had already been measured by that date, so a run cannot learn
        from something that had not happened yet. ``None`` keeps live-run
        behaviour unchanged.
        """
        await set_org_context(session, org_id)
        query = f"{ticker.upper()} investment thesis lessons"
        settings = self._settings or get_settings()
        query_embedding, embed_source = await embed_text(query, settings=settings)
        logger.info(
            "retrieve_relevant_lessons ticker=%s embed_source=%s",
            ticker.upper(),
            embed_source,
        )
        scored = await self._lesson_repo.search_similar_with_scores(
            session,
            org_id,
            query_embedding,
            limit=limit,
            as_of=as_of,
        )
        if scored:
            for rank, (lesson, similarity) in enumerate(scored, start=1):
                logger.info(
                    "retrieve_relevant_lessons rank=%d lesson_id=%s ticker=%s similarity=%.4f",
                    rank,
                    lesson.id,
                    ticker.upper(),
                    similarity,
                )
            return [lesson.text for lesson, _similarity in scored]

        fallback = await self._lesson_repo.list_for_org(session, org_id, limit=limit, as_of=as_of)
        if fallback:
            logger.info(
                "retrieve_relevant_lessons fallback ticker=%s count=%d (no embeddings)",
                ticker.upper(),
                len(fallback),
            )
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
            outcomes = await self._outcome_repo.list_by_decision(
                session, decision.id, org_id=org_id
            )
            lesson = await self._lesson_repo.get_by_decision(session, decision.id, org_id=org_id)
            items.append(
                {
                    "decision": decision,
                    "outcomes": outcomes,
                    "lesson": lesson,
                }
            )

        return {"items": items, "total": total, "limit": limit, "offset": offset}

    async def ship_decision(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
        destination: str,
    ) -> dict[str, Any] | None:
        await set_org_context(session, org_id)
        decision = await self._decision_repo.mark_shipped(session, decision_id, org_id, destination)
        if decision is None:
            return None
        outcomes = await self._outcome_repo.list_by_decision(session, decision_id, org_id=org_id)
        lesson = await self._lesson_repo.get_by_decision(session, decision_id, org_id=org_id)
        debate = await load_debate_cases(session, decision)
        return {
            "decision": decision,
            "outcomes": outcomes,
            "lesson": lesson,
            "bull_case": debate.bull_case,
            "bear_case": debate.bear_case,
        }

    async def get_decision_detail(
        self,
        session: AsyncSession,
        org_id: UUID,
        decision_id: UUID,
    ) -> dict[str, Any] | None:
        await set_org_context(session, org_id)
        decision = await self._decision_repo.get_by_id(session, decision_id, org_id=org_id)
        if decision is None or decision.org_id != org_id:
            return None
        outcomes = await self._outcome_repo.list_by_decision(session, decision_id, org_id=org_id)
        lesson = await self._lesson_repo.get_by_decision(session, decision_id, org_id=org_id)
        debate = await load_debate_cases(session, decision)
        return {
            "decision": decision,
            "outcomes": outcomes,
            "lesson": lesson,
            "bull_case": debate.bull_case,
            "bear_case": debate.bear_case,
        }

    async def get_calibration_stats(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> dict[str, Any]:
        await set_org_context(session, org_id)
        stats = await self._outcome_repo.calibration_stats(session, org_id)
        rolling = await self._rolling_30d_accuracy(session, org_id)
        # Decisions no human approved (QA D9) are their own cohort, never in the rates above.
        auto = await self._outcome_repo.calibration_stats(session, org_id, cohort="auto_approved")
        return {
            "hit_rate": stats["hit_rate"],
            "total_outcomes": stats["total_outcomes"],
            "scored_outcomes": stats["scored_outcomes"],
            "unscored_outcomes": stats["unscored_outcomes"],
            "correct_outcomes": stats["correct_outcomes"],
            "by_horizon": stats["by_horizon"],
            "rolling_30d_accuracy": rolling,
            "auto_approved": {
                "hit_rate": auto["hit_rate"],
                "total_outcomes": auto["total_outcomes"],
                "scored_outcomes": auto["scored_outcomes"],
                "correct_outcomes": auto["correct_outcomes"],
            },
        }

    async def _return_for_horizon(
        self,
        session: AsyncSession,
        org_id: UUID,
        symbol: str,
        decided_date: date,
        horizon: str,
    ) -> tuple[float | None, date, date]:
        return await self._market_repo.compute_horizon_return(
            session, org_id, symbol, decided_date, horizon
        )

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
    ) -> float | None:
        """Hit rate over scored outcomes measured in the last 30 days; None if none."""
        cutoff = datetime.now(UTC) - timedelta(days=30)
        outcomes = await self._outcome_repo.list_for_org(
            session, org_id, limit=1000, cohort="reviewed"
        )
        results = [_result_of(o)[0] for o in outcomes if o.measured_at >= cutoff]
        scored = [r for r in results if r is not OutcomeResult.UNSCORED]
        if not scored:
            return None
        correct = sum(1 for r in scored if r is OutcomeResult.CORRECT)
        return round(correct / len(scored), 4)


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


def resolve_return(
    market_return: float | None,
    symbol: str,
    horizon: str,
    *,
    kind: str,
) -> tuple[float, str]:
    """Return (value, source): finite price_series data when available, else a stub.

    Stub-sourced outcomes are labelled and excluded from every hit rate.
    """
    real = finite_or_none(market_return)
    if real is not None:
        return real, "price_series"
    return _stub_return(symbol, horizon, kind=kind), "stub"


def _result_of(outcome: Any) -> tuple[OutcomeResult, UnscoredReason | None]:
    return stored_result(
        realized=outcome.realized_return,
        benchmark=outcome.benchmark_return,
        returns_source=getattr(outcome, "returns_source", None),
        was_correct=bool(outcome.was_correct),
    )


def _fmt_return(value: float | None) -> str:
    real = finite_or_none(value)
    return "—" if real is None else f"{real:.2%}"


def _stub_return(symbol: str, horizon: str, *, kind: str) -> float:
    seed = f"{symbol}:{horizon}:{kind}".encode()
    digest = hashlib.sha256(seed).digest()
    value = struct.unpack("!d", digest[:8])[0]
    normalized = (value % 1000) / 1000.0
    base = (normalized - 0.5) * 0.2
    if kind == "benchmark":
        return round(base * 0.6, 6)
    return round(base, 6)


# Backward-compatible re-export for tests and callers.
def stub_embed(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    from quorum.services.embedding_service import stub_embed as _stub_embed

    return _stub_embed(text, dim=dim)


def _build_lesson_text(
    decision: Any,
    outcomes: list[Any],
    *,
    returns_source: str = "price_series",
) -> str:
    outcome_bits = []
    for outcome in outcomes:
        result, reason = _result_of(outcome)
        if reason is not None:
            verdict = _UNSCORED_LABELS[reason]
        else:
            verdict = "correct" if result is OutcomeResult.CORRECT else "incorrect"
        outcome_bits.append(
            f"{outcome.horizon}: return={_fmt_return(outcome.realized_return)} "
            f"vs benchmark={_fmt_return(outcome.benchmark_return)} ({verdict})"
        )
    outcome_summary = "; ".join(outcome_bits) if outcome_bits else "outcomes pending"
    prefix = ""
    if not outcomes:
        prefix = "[STUB] "
    elif returns_source == "stub":
        prefix = "[STUB RETURNS] "
    thesis = shorten(decision.thesis_summary, LESSON_THESIS_CHARS)
    return (
        f"{prefix}Lesson for {decision.ticker} ({decision.action}, "
        f"conviction={decision.conviction:.2f}): {thesis}. "
        f"Outcomes: {outcome_summary}."
    )
