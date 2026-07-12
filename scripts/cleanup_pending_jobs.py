"""Purge stuck Arq jobs, Redis run streams, and orphaned analysis/ingestion rows."""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import get_settings
from quorum.domain.models import (
    AgentStep,
    AlertEvent,
    AnalysisRun,
    Claim,
    ClaimEvidence,
    DebateTranscript,
    Decision,
    Evidence,
    IngestionRun,
    Organization,
    Outcome,
    Report,
)
from quorum.infra.db import dispose_engine, get_session_factory, set_org_context
from quorum.infra.redis_client import close_redis, get_redis

logger = logging.getLogger(__name__)

_STALE_ANALYSIS_STATUSES = ("pending", "running", "failed")
_STALE_INGESTION_STATUSES = ("pending", "running")


async def _delete_analysis_run(session: AsyncSession, org_id: UUID, run_id: UUID) -> None:
    claim_ids = (
        await session.execute(select(Claim.id).where(Claim.analysis_run_id == run_id))
    ).scalars().all()
    if claim_ids:
        await session.execute(delete(ClaimEvidence).where(ClaimEvidence.claim_id.in_(claim_ids)))
        await session.execute(delete(Claim).where(Claim.id.in_(claim_ids)))

    decision_ids = (
        await session.execute(select(Decision.id).where(Decision.analysis_run_id == run_id))
    ).scalars().all()
    if decision_ids:
        await session.execute(delete(Outcome).where(Outcome.decision_id.in_(decision_ids)))
        await session.execute(delete(Decision).where(Decision.id.in_(decision_ids)))

    await session.execute(delete(AgentStep).where(AgentStep.analysis_run_id == run_id))
    await session.execute(delete(DebateTranscript).where(DebateTranscript.analysis_run_id == run_id))
    await session.execute(delete(Report).where(Report.analysis_run_id == run_id))
    await session.execute(delete(AlertEvent).where(AlertEvent.analysis_run_id == run_id))
    await session.execute(
        update(Evidence).where(Evidence.analysis_run_id == run_id).values(analysis_run_id=None)
    )
    await session.execute(delete(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.org_id == org_id))


async def cleanup_pending_jobs(
    *,
    keep_run_ids: set[UUID],
    dry_run: bool = False,
    include_failed: bool = True,
) -> dict[str, int | list[str]]:
    settings = get_settings()
    factory = get_session_factory(settings)
    redis = get_redis(settings)

    removed_run_ids: list[str] = []
    statuses = list(_STALE_ANALYSIS_STATUSES if include_failed else ("pending", "running"))
    ingestion_count = 0

    async with factory() as session:
        org_ids = list((await session.execute(select(Organization.id))).scalars().all())
        runs_to_delete: list[tuple[UUID, UUID]] = []

        for org_id in org_ids:
            await set_org_context(session, org_id)
            analysis_rows = (
                await session.execute(
                    select(AnalysisRun).where(
                        AnalysisRun.org_id == org_id,
                        AnalysisRun.status.in_(statuses),
                    )
                )
            ).scalars().all()
            for run in analysis_rows:
                if run.id in keep_run_ids:
                    continue
                runs_to_delete.append((org_id, run.id))

            ingestion_rows = (
                await session.execute(
                    select(IngestionRun).where(
                        IngestionRun.org_id == org_id,
                        IngestionRun.status.in_(_STALE_INGESTION_STATUSES),
                    )
                )
            ).scalars().all()
            ingestion_count += len(ingestion_rows)
            if not dry_run:
                for row in ingestion_rows:
                    await session.delete(row)

        if dry_run:
            arq_count = 0
            async for _ in redis.scan_iter(match="arq:*", count=200):
                arq_count += 1
            return {
                "analysis_runs_removed": len(runs_to_delete),
                "ingestion_runs_removed": ingestion_count,
                "redis_arq_keys_removed": arq_count,
                "redis_run_streams_removed": len(runs_to_delete),
                "removed_run_ids": [str(run_id) for _, run_id in runs_to_delete],
            }

        for org_id, run_id in runs_to_delete:
            await set_org_context(session, org_id)
            await _delete_analysis_run(session, org_id, run_id)
            removed_run_ids.append(str(run_id))

        await session.commit()

    arq_keys = [key async for key in redis.scan_iter(match="arq:*", count=200)]
    arq_removed = int(await redis.delete(*arq_keys)) if arq_keys else 0

    stream_keys = [f"run:{run_id}:events" for _, run_id in runs_to_delete]
    streams_removed = int(await redis.delete(*stream_keys)) if stream_keys else 0

    return {
        "analysis_runs_removed": len(runs_to_delete),
        "ingestion_runs_removed": ingestion_count,
        "redis_arq_keys_removed": arq_removed,
        "redis_run_streams_removed": streams_removed,
        "removed_run_ids": removed_run_ids,
    }


async def _async_main() -> int:
    parser = argparse.ArgumentParser(description="Clean pending/stuck jobs and related run data.")
    parser.add_argument(
        "--keep-run",
        action="append",
        default=[],
        help="Analysis run UUID to preserve (repeatable).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be deleted without making changes.",
    )
    parser.add_argument(
        "--skip-failed",
        action="store_true",
        help="Only remove pending/running analysis runs (keep failed history).",
    )
    args = parser.parse_args()

    keep_ids = {UUID(value) for value in args.keep_run}
    stats = await cleanup_pending_jobs(
        keep_run_ids=keep_ids,
        dry_run=args.dry_run,
        include_failed=not args.skip_failed,
    )

    print(f"cleanup at {datetime.now(UTC).isoformat()}")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    await close_redis()
    await dispose_engine()
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    return asyncio.run(_async_main())


if __name__ == "__main__":
    raise SystemExit(main())
