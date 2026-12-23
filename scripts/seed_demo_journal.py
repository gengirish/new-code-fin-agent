#!/usr/bin/env python3
"""Seed completed journal decisions with outcomes for flywheel demo — CLI only."""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from quorum.config import get_settings
from quorum.domain.models import Organization
from quorum.infra.db import dispose_engine, get_session_factory, set_org_context
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.services.memory_service import MemoryService

DEMO_ORG_SLUG = "demo"

DEMO_RUN_MSFT = UUID("d0111111-1111-4111-8111-111111111101")
DEMO_RUN_NVDA = UUID("d0111111-1111-4111-8111-111111111102")
DEMO_RUN_GOOG = UUID("d0111111-1111-4111-8111-111111111103")
DEMO_DECISION_MSFT = UUID("d0222222-2222-4222-8222-222222222201")
DEMO_DECISION_NVDA = UUID("d0222222-2222-4222-8222-222222222202")
DEMO_DECISION_GOOG = UUID("d0222222-2222-4222-8222-222222222203")


@dataclass(frozen=True)
class DemoOutcome:
    horizon: str
    realized_return: float
    benchmark_return: float
    was_correct: bool


@dataclass(frozen=True)
class DemoDecision:
    run_id: UUID
    decision_id: UUID
    ticker: str
    action: str
    conviction: float
    thesis_summary: str
    dissent_summary: str
    days_ago: int
    shipped_to: str | None
    outcomes: tuple[DemoOutcome, ...]


DEMO_DECISIONS: tuple[DemoDecision, ...] = (
    DemoDecision(
        run_id=DEMO_RUN_MSFT,
        decision_id=DEMO_DECISION_MSFT,
        ticker="MSFT",
        action="buy",
        conviction=0.74,
        thesis_summary=(
            "Azure re-acceleration and Copilot monetization support an overweight stance."
        ),
        dissent_summary="Bear case: PC cyclicality and antitrust overhang.",
        days_ago=45,
        shipped_to="ic",
        outcomes=(
            DemoOutcome("1w", 0.031, 0.012, True),
            DemoOutcome("1m", 0.058, 0.021, True),
        ),
    ),
    DemoDecision(
        run_id=DEMO_RUN_NVDA,
        decision_id=DEMO_DECISION_NVDA,
        ticker="NVDA",
        action="buy",
        conviction=0.68,
        thesis_summary="Data-center GPU demand remains the primary earnings driver.",
        dissent_summary="Valuation embeds aggressive multi-year growth.",
        days_ago=60,
        shipped_to=None,
        outcomes=(
            DemoOutcome("1w", 0.042, 0.015, True),
            DemoOutcome("1m", -0.018, 0.019, False),
        ),
    ),
    DemoDecision(
        run_id=DEMO_RUN_GOOG,
        decision_id=DEMO_DECISION_GOOG,
        ticker="GOOG",
        action="hold",
        conviction=0.55,
        thesis_summary="Search resilience offsets cloud margin pressure; wait for clearer ad recovery.",
        dissent_summary="Regulatory risk could compress multiples faster than fundamentals improve.",
        days_ago=35,
        shipped_to="internal",
        outcomes=(
            DemoOutcome("1w", 0.004, 0.006, True),
            DemoOutcome("1m", 0.011, 0.014, True),
        ),
    ),
)


async def seed(*, org_slug: str, dry_run: bool) -> None:
    settings = get_settings()
    factory = get_session_factory(settings)
    run_repo = AnalysisRunRepository()
    decision_repo = DecisionRepository()
    outcome_repo = OutcomeRepository()
    memory_service = MemoryService(settings=settings)

    async with factory() as session:
        org_result = await session.execute(
            select(Organization).where(Organization.slug == org_slug)
        )
        org = org_result.scalar_one_or_none()
        if org is None:
            msg = f"Organization '{org_slug}' not found. Run scripts/seed_dev.py first."
            print(msg, file=sys.stderr)
            raise RuntimeError(msg)

        await set_org_context(session, org.id)
        print(f"Seeding journal demo data for org: {org.name} ({org.slug})")

        for entry in DEMO_DECISIONS:
            await _seed_decision(
                session,
                org_id=org.id,
                entry=entry,
                run_repo=run_repo,
                decision_repo=decision_repo,
                outcome_repo=outcome_repo,
                memory_service=memory_service,
            )

        if dry_run:
            await session.rollback()
            print("Dry run — no changes committed.")
        else:
            await session.commit()
            print("Journal demo seed complete.")


async def _seed_decision(
    session,
    *,
    org_id: UUID,
    entry: DemoDecision,
    run_repo: AnalysisRunRepository,
    decision_repo: DecisionRepository,
    outcome_repo: OutcomeRepository,
    memory_service: MemoryService,
) -> None:
    decided_at = datetime.now(UTC) - timedelta(days=entry.days_ago)
    completed_at = decided_at + timedelta(minutes=4)

    run = await run_repo.get_by_id(session, entry.run_id, org_id=org_id)
    if run is None:
        run = await run_repo.create(
            session,
            org_id=org_id,
            ticker_symbol=entry.ticker,
            config={"demo_journal_seed": True},
            prompt_version="v1",
            mode="live",
            run_id=entry.run_id,
        )
        run.status = "completed"
        run.conviction = entry.conviction
        run.cost_usd = 0.42
        run.started_at = decided_at - timedelta(minutes=5)
        run.completed_at = completed_at
        await session.flush()
        print(f"Created completed run: {entry.ticker} ({entry.run_id})")
    else:
        print(f"Run already exists: {entry.ticker} ({entry.run_id})")

    decision = await decision_repo.get_by_id(session, entry.decision_id, org_id=org_id)
    if decision is None:
        decision = await decision_repo.create(
            session,
            org_id=org_id,
            analysis_run_id=entry.run_id,
            ticker=entry.ticker,
            action=entry.action,
            conviction=entry.conviction,
            thesis_summary=entry.thesis_summary,
            dissent_summary=entry.dissent_summary,
            decided_at=decided_at,
            decision_id=entry.decision_id,
        )
        print(f"Created decision: {entry.ticker} ({entry.decision_id})")
    else:
        print(f"Decision already exists: {entry.ticker} ({entry.decision_id})")

    if entry.shipped_to and decision.shipped_to is None:
        await decision_repo.mark_shipped(session, entry.decision_id, org_id, entry.shipped_to)

    for outcome in entry.outcomes:
        existing = await outcome_repo.get_by_decision_and_horizon(
            session, entry.decision_id, outcome.horizon, org_id=org_id
        )
        if existing is not None:
            continue
        await outcome_repo.create(
            session,
            org_id=org_id,
            decision_id=entry.decision_id,
            horizon=outcome.horizon,
            realized_return=outcome.realized_return,
            benchmark_return=outcome.benchmark_return,
            # Hand-written demo returns, not measured prices.
            returns_source="stub",
            was_correct=outcome.was_correct,
            measured_at=decided_at + timedelta(days={"1w": 7, "1m": 30, "3m": 90}[outcome.horizon]),
        )
        print(f"  outcome {outcome.horizon} for {entry.ticker}")

    lesson_id = await memory_service.generate_lesson(session, org_id, entry.decision_id)
    if lesson_id:
        print(f"  lesson for {entry.ticker} ({lesson_id})")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed flywheel journal demo decisions with stub outcomes (idempotent CLI)."
    )
    parser.add_argument(
        "--org-slug",
        default=DEMO_ORG_SLUG,
        help=f"Organization slug to seed (default: {DEMO_ORG_SLUG})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run seed logic but roll back instead of committing.",
    )
    args = parser.parse_args()

    if not get_settings().database_url:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    try:
        asyncio.run(seed(org_slug=args.org_slug, dry_run=args.dry_run))
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        asyncio.run(dispose_engine())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
