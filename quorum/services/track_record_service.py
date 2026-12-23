"""Forward track record: weekly plan, tamper-evident log, batch sealing, verification.

Definitions are pre-registered in ``docs/TRACK_RECORD.md``. Orchestration of the actual
graph runs lives in ``quorum/workers/track_record_tasks.py``; this service owns what is
written to the append-only log.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.agents.llm_tiers import TIER_NODE_DEFAULTS, resolve_tier
from quorum.config import Settings, get_settings
from quorum.domain.track_record import (
    FINALIZATION_SOURCE,
    GENESIS_HASH,
    Universe,
    VerifyResult,
    batch_id_for,
    batch_summary,
    compute_batch_digest,
    compute_entry_hash,
    entry_payload,
    load_universe,
    tickers_for_week,
    verify_batches,
    verify_chain,
)
from quorum.domain.track_record_models import TrackRecordBatch, TrackRecordEntry
from quorum.infra.db import set_org_context
from quorum.ingestion.base import ingestion_stub_enabled
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.track_record import TrackRecordRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WeekPlan:
    batch_id: str
    universe_version: str
    tickers: list[str]


def llm_routes_for_run(run_config: Mapping[str, Any] | None) -> dict[str, Any]:
    """Model routes behind a decision, for the log.

    Prefers the per-run record ``run.config["llm_routes"]`` (what each node actually
    used). Until a run carries one, falls back to the static tier-to-model mapping resolved
    from ``llm_tiers`` and says so. Kept in one place so the source can switch later.
    """
    recorded = (run_config or {}).get("llm_routes")
    if recorded:
        return {"source": "run_config", "routes": recorded}
    tiers = {}
    for tier in ("fast", "standard", "premium"):
        resolved = resolve_tier(tier)  # type: ignore[arg-type]
        tiers[tier] = f"{resolved.provider}:{resolved.model}"
    return {
        "source": "static_tier_map",
        "tiers": tiers,
        "nodes": dict(TIER_NODE_DEFAULTS),
    }


class TrackRecordService:
    def __init__(
        self,
        *,
        repo: TrackRecordRepository | None = None,
        decision_repo: DecisionRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo or TrackRecordRepository()
        self._decision_repo = decision_repo or DecisionRepository()
        self._run_repo = run_repo or AnalysisRunRepository()
        self._settings = settings or get_settings()

    # -- configuration and planning -------------------------------------------------

    def org_id(self) -> UUID | None:
        raw = (self._settings.track_record_org_id or "").strip()
        if not raw:
            return None
        try:
            return UUID(raw)
        except ValueError:
            return None

    def preflight(self) -> tuple[bool, str]:
        """Whether a weekly run may start. Never lets a stub run into the record."""
        if self.org_id() is None:
            return False, "TRACK_RECORD_ORG_ID is not set to a valid UUID"
        if stub_mode_enabled():
            return False, "LLM keys missing or QUORUM_LLM_STUB set; refusing to record stub runs"
        if ingestion_stub_enabled():
            return False, "QUORUM_INGESTION_STUB set; refusing to record stub runs"
        return True, ""

    def plan_week(self, today: date, universe: Universe | None = None) -> WeekPlan:
        uni = universe or load_universe()
        return WeekPlan(
            batch_id=batch_id_for(today),
            universe_version=uni.version,
            tickers=tickers_for_week(today, uni),
        )

    # -- the log --------------------------------------------------------------------

    async def is_recorded(
        self, session: AsyncSession, org_id: UUID, batch_id: str, ticker: str
    ) -> bool:
        await set_org_context(session, org_id)
        return (
            await self._repo.entry_for_batch_ticker(session, org_id, batch_id, ticker) is not None
        )

    async def is_sealed(self, session: AsyncSession, org_id: UUID, batch_id: str) -> bool:
        await set_org_context(session, org_id)
        return await self._repo.get_batch(session, org_id, batch_id) is not None

    async def record_decision(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        batch_id: str,
        universe_version: str,
    ) -> TrackRecordEntry | None:
        """Append one finalized track-record decision to the hash chain.

        Returns ``None`` (and logs why) when the run is not eligible: no decision, not a
        track-record auto-finalization, or not a ``live`` run.
        """
        await set_org_context(session, org_id)
        decision = await self._decision_repo.get_by_run_id(session, run_id, org_id=org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if decision is None or run is None or decision.org_id != org_id:
            logger.warning("track record: run %s has no decision; not recorded", run_id)
            return None
        if decision.finalization_source != FINALIZATION_SOURCE:
            logger.warning("track record: decision %s was not auto-finalized", decision.id)
            return None
        if run.mode != "live":
            logger.warning(
                "track record: run %s mode=%s is not live; not recorded", run_id, run.mode
            )
            return None

        await self._repo.lock_chain(session, org_id)
        seq, prev_hash = await self._repo.next_link(session, org_id)
        routes = llm_routes_for_run(run.config)
        payload = entry_payload(
            seq=seq,
            batch_id=batch_id,
            decision_id=str(decision.id),
            ticker=decision.ticker,
            rating=decision.action,
            p_outperform=decision.p_outperform,
            decided_at=decision.decided_at,
            model_routes=routes,
            universe_version=universe_version,
            finalization_source=decision.finalization_source,
        )
        entry = TrackRecordEntry(
            id=uuid4(),
            org_id=org_id,
            seq=seq,
            batch_id=batch_id,
            decision_id=decision.id,
            ticker=decision.ticker,
            rating=decision.action,
            p_outperform=payload["p_outperform"],
            decided_at=decision.decided_at,
            model_routes=routes,
            universe_version=universe_version,
            finalization_source=decision.finalization_source,
            prev_hash=prev_hash,
            entry_hash=compute_entry_hash(prev_hash, payload),
        )
        await self._repo.insert_entry(session, entry)
        return entry

    async def seal_batch(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        batch_id: str,
        universe_version: str,
        missing_tickers: list[str] | None = None,
    ) -> TrackRecordBatch:
        """Seal the week's batch digest. Idempotent: a sealed batch is returned as-is."""
        await set_org_context(session, org_id)
        await self._repo.lock_chain(session, org_id)
        existing = await self._repo.get_batch(session, org_id, batch_id)
        if existing is not None:
            return existing
        entries = await self._repo.list_entries(session, org_id, batch_id=batch_id)
        previous = await self._repo.last_batch(session, org_id)
        prev_digest = previous.digest if previous is not None else GENESIS_HASH
        if entries:
            head, first_seq, last_seq = entries[-1].entry_hash, entries[0].seq, entries[-1].seq
        else:
            head, first_seq, last_seq = GENESIS_HASH, None, None
        summary = batch_summary(
            batch_id=batch_id,
            universe_version=universe_version,
            first_seq=first_seq,
            last_seq=last_seq,
            entry_count=len(entries),
            head_hash=head,
        )
        batch = TrackRecordBatch(
            id=uuid4(),
            org_id=org_id,
            seq=(previous.seq + 1) if previous is not None else 1,
            batch_id=batch_id,
            universe_version=universe_version,
            first_seq=first_seq,
            last_seq=last_seq,
            entry_count=len(entries),
            head_hash=head,
            prev_digest=prev_digest,
            digest=compute_batch_digest(prev_digest, summary),
            missing_tickers=sorted(missing_tickers or []),
        )
        await self._repo.insert_batch(session, batch)
        return batch

    # -- export and verification ----------------------------------------------------

    async def export_rows(
        self, session: AsyncSession, org_id: UUID
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """``(entries, batches)`` in the public, hash-verifiable JSON form."""
        await set_org_context(session, org_id)
        entries = [
            {
                **entry_payload(
                    seq=e.seq,
                    batch_id=e.batch_id,
                    decision_id=str(e.decision_id),
                    ticker=e.ticker,
                    rating=e.rating,
                    p_outperform=e.p_outperform,
                    decided_at=e.decided_at,
                    model_routes=e.model_routes,
                    universe_version=e.universe_version,
                    finalization_source=e.finalization_source,
                ),
                "prev_hash": e.prev_hash,
                "entry_hash": e.entry_hash,
            }
            for e in await self._repo.list_entries(session, org_id)
        ]
        batches = [
            {
                "seq": b.seq,
                "batch_id": b.batch_id,
                "universe_version": b.universe_version,
                "first_seq": b.first_seq,
                "last_seq": b.last_seq,
                "entry_count": b.entry_count,
                "head_hash": b.head_hash,
                "prev_digest": b.prev_digest,
                "digest": b.digest,
                "missing_tickers": b.missing_tickers,
            }
            for b in await self._repo.list_batches(session, org_id)
        ]
        return entries, batches

    async def verify(self, session: AsyncSession, org_id: UUID) -> dict[str, Any]:
        entries, batches = await self.export_rows(session, org_id)
        chain: VerifyResult = verify_chain(entries)
        digests: VerifyResult = verify_batches(batches, entries)
        return {
            "ok": chain.ok and digests.ok,
            "entries": {
                "checked": chain.checked,
                "ok": chain.ok,
                "reason": chain.reason,
                "bad_seq": chain.bad_seq,
                "head_hash": chain.head_hash,
            },
            "batches": {
                "checked": digests.checked,
                "ok": digests.ok,
                "reason": digests.reason,
                "bad_seq": digests.bad_seq,
            },
        }
