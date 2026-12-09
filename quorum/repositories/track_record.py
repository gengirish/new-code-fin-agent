"""Append-only persistence for the forward track record.

This repository deliberately exposes no update or delete method: entries, batches and
snapshots are only ever inserted. Migration 014 adds database triggers that reject
UPDATE / DELETE / TRUNCATE as a second line of defence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import AnalysisRun, Decision, Outcome
from quorum.domain.track_record import GENESIS_HASH
from quorum.domain.track_record_models import (
    TrackRecordBatch,
    TrackRecordEntry,
    TrackRecordSnapshot,
)


@dataclass(frozen=True)
class ScoringRow:
    """One decision in the record, with the outcome (if matured) at one horizon."""

    decision_id: UUID
    ticker: str
    rating: str
    p_outperform: float | None
    run_mode: str
    horizon: str | None
    realized_return: float | None
    benchmark_return: float | None
    was_correct: bool | None
    returns_source: str | None
    measured_at: datetime | None


class TrackRecordRepository:
    async def lock_chain(self, session: AsyncSession, org_id: UUID) -> None:
        """Serialise appenders for one org's chain for the rest of the transaction."""
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"track_record:{org_id}"},
        )

    async def next_link(self, session: AsyncSession, org_id: UUID) -> tuple[int, str]:
        """``(seq, prev_hash)`` for the next entry. Call after ``lock_chain``."""
        result = await session.execute(
            select(TrackRecordEntry.seq, TrackRecordEntry.entry_hash)
            .where(TrackRecordEntry.org_id == org_id)
            .order_by(TrackRecordEntry.seq.desc())
            .limit(1)
        )
        row = result.first()
        if row is None:
            return 1, GENESIS_HASH
        return int(row[0]) + 1, str(row[1])

    async def insert_entry(self, session: AsyncSession, entry: TrackRecordEntry) -> None:
        session.add(entry)
        await session.flush()

    async def entry_for_batch_ticker(
        self, session: AsyncSession, org_id: UUID, batch_id: str, ticker: str
    ) -> TrackRecordEntry | None:
        result = await session.execute(
            select(TrackRecordEntry).where(
                TrackRecordEntry.org_id == org_id,
                TrackRecordEntry.batch_id == batch_id,
                TrackRecordEntry.ticker == ticker.upper(),
            )
        )
        return result.scalar_one_or_none()

    async def list_entries(
        self, session: AsyncSession, org_id: UUID, *, batch_id: str | None = None
    ) -> list[TrackRecordEntry]:
        stmt = select(TrackRecordEntry).where(TrackRecordEntry.org_id == org_id)
        if batch_id is not None:
            stmt = stmt.where(TrackRecordEntry.batch_id == batch_id)
        result = await session.execute(stmt.order_by(TrackRecordEntry.seq))
        return list(result.scalars().all())

    async def get_batch(
        self, session: AsyncSession, org_id: UUID, batch_id: str
    ) -> TrackRecordBatch | None:
        result = await session.execute(
            select(TrackRecordBatch).where(
                TrackRecordBatch.org_id == org_id, TrackRecordBatch.batch_id == batch_id
            )
        )
        return result.scalar_one_or_none()

    async def last_batch(self, session: AsyncSession, org_id: UUID) -> TrackRecordBatch | None:
        result = await session.execute(
            select(TrackRecordBatch)
            .where(TrackRecordBatch.org_id == org_id)
            .order_by(TrackRecordBatch.seq.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def insert_batch(self, session: AsyncSession, batch: TrackRecordBatch) -> None:
        session.add(batch)
        await session.flush()

    async def list_batches(self, session: AsyncSession, org_id: UUID) -> list[TrackRecordBatch]:
        result = await session.execute(
            select(TrackRecordBatch)
            .where(TrackRecordBatch.org_id == org_id)
            .order_by(TrackRecordBatch.seq)
        )
        return list(result.scalars().all())

    async def insert_snapshot(self, session: AsyncSession, snapshot: TrackRecordSnapshot) -> None:
        session.add(snapshot)
        await session.flush()

    async def latest_snapshot(
        self, session: AsyncSession, org_id: UUID
    ) -> TrackRecordSnapshot | None:
        result = await session.execute(
            select(TrackRecordSnapshot)
            .where(TrackRecordSnapshot.org_id == org_id)
            .order_by(TrackRecordSnapshot.computed_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def scoring_rows(self, session: AsyncSession, org_id: UUID) -> list[ScoringRow]:
        """Every chained decision joined to its run mode and any measured outcomes.

        A decision with no outcome yet yields one row with ``horizon=None`` so exclusion
        counts can be reported; a matured decision yields one row per measured horizon.
        """
        stmt: Any = (
            select(Decision, AnalysisRun.mode, Outcome)
            .join(TrackRecordEntry, TrackRecordEntry.decision_id == Decision.id)
            .join(AnalysisRun, AnalysisRun.id == Decision.analysis_run_id)
            .outerjoin(Outcome, Outcome.decision_id == Decision.id)
            .where(TrackRecordEntry.org_id == org_id)
            .order_by(Decision.decided_at, Outcome.horizon)
        )
        result = await session.execute(stmt)
        rows: list[ScoringRow] = []
        for decision, mode, outcome in result.all():
            rows.append(
                ScoringRow(
                    decision_id=decision.id,
                    ticker=decision.ticker,
                    rating=decision.action,
                    p_outperform=decision.p_outperform,
                    run_mode=mode,
                    horizon=outcome.horizon if outcome else None,
                    realized_return=outcome.realized_return if outcome else None,
                    benchmark_return=outcome.benchmark_return if outcome else None,
                    was_correct=outcome.was_correct if outcome else None,
                    returns_source=outcome.returns_source if outcome else None,
                    measured_at=outcome.measured_at if outcome else None,
                )
            )
        return rows

    async def count_entries(self, session: AsyncSession, org_id: UUID) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(TrackRecordEntry)
            .where(TrackRecordEntry.org_id == org_id)
        )
        return int(result.scalar_one())
