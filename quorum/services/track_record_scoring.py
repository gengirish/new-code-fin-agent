"""Nightly aggregate for the forward track record.

Definitions are pre-registered in ``docs/TRACK_RECORD.md``. The math is the shared
``quorum.domain.calibration`` code, the same functions the Phase III harness uses. Outcomes
are produced by the existing outcome job (``MemoryService.measure_outcomes``); this service
only reads them back through ``TrackRecordRepository`` and never re-measures anything.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.calibration import (
    DECILE_BINS,
    LOG_LOSS_EPS,
    Scored,
    bootstrap_ci,
    brier_score,
    expected_calibration_error,
    log_loss,
    reliability_bins,
    threshold_accuracy,
)
from quorum.domain.track_record_models import TrackRecordSnapshot
from quorum.infra.db import set_org_context
from quorum.repositories.track_record import ScoringRow, TrackRecordRepository
from quorum.services.memory_service import HOLD_ALPHA_THRESHOLD

DEFINITIONS = "docs/TRACK_RECORD.md"
HORIZONS = ("1m", "3m")
PRIMARY_HORIZON = "3m"
ALWAYS_HALF_BRIER = 0.25


def _ci(scored: Sequence[Scored], stat: Any) -> list[float] | None:
    interval = bootstrap_ci(scored, stat)
    return None if interval is None else [interval[0], interval[1]]


def _horizon_block(rows: list[ScoringRow], horizon: str, decisions_total: int) -> dict[str, Any]:
    at_horizon = [r for r in rows if r.horizon == horizon]
    eligible = [
        r
        for r in at_horizon
        if r.p_outperform is not None
        and r.run_mode == "live"
        and r.returns_source == "price_series"
        and r.realized_return is not None
        and r.benchmark_return is not None
    ]
    scored: list[Scored] = [
        (float(r.p_outperform), 1.0 if r.realized_return > r.benchmark_return else 0.0)  # type: ignore[operator, arg-type]
        for r in eligible
    ]
    n = len(scored)
    exclusions = {
        "decisions_in_record": decisions_total,
        "outcome_not_matured": decisions_total - len({r.decision_id for r in at_horizon}),
        "stub_or_degraded_run": sum(1 for r in at_horizon if r.run_mode != "live"),
        "stub_outcome": sum(1 for r in at_horizon if r.returns_source != "price_series"),
        "no_forecast": sum(1 for r in at_horizon if r.p_outperform is None),
    }
    block: dict[str, Any] = {"horizon": horizon, "n": n, "exclusions": exclusions}
    if n == 0:
        return {**block, "metrics": None, "baselines": None, "reliability": []}

    base_rate = sum(y for _, y in scored) / n
    brier = brier_score(scored)
    ll = log_loss(scored)
    acc = threshold_accuracy(scored)
    rating_accuracy = sum(1 for r in eligible if r.was_correct) / n
    brier_ci = _ci(scored, brier_score)
    hold_hits = sum(
        1
        for r in eligible
        if abs(r.realized_return - r.benchmark_return) <= HOLD_ALPHA_THRESHOLD  # type: ignore[operator]
    )
    block["metrics"] = {
        "brier": brier,
        "brier_ci95": brier_ci,
        "log_loss": ll,
        "log_loss_ci95": _ci(scored, log_loss),
        "accuracy": acc,
        "accuracy_ci95": _ci(scored, threshold_accuracy),
        "rating_accuracy": rating_accuracy,
        "ece": expected_calibration_error(scored, DECILE_BINS),
        "brier_minus_always_half": brier - ALWAYS_HALF_BRIER,
        "brier_minus_always_half_ci95": (
            None
            if brier_ci is None
            else [brier_ci[0] - ALWAYS_HALF_BRIER, brier_ci[1] - ALWAYS_HALF_BRIER]
        ),
        "base_rate_outperform": base_rate,
    }
    block["baselines"] = {
        "always_0_5": {
            "brier": ALWAYS_HALF_BRIER,
            "log_loss": math.log(2.0),
            "ece": abs(0.5 - base_rate),
        },
        "always_outperform_accuracy": base_rate,
        "always_hold_rating_accuracy": hold_hits / n,
    }
    block["reliability"] = reliability_bins(scored, DECILE_BINS)
    return block


def build_snapshot(rows: list[ScoringRow], *, computed_at: datetime) -> dict[str, Any]:
    """Pure aggregate over the chained decisions. Stub runs never enter a metric."""
    decisions_total = len({r.decision_id for r in rows})
    horizons = {h: _horizon_block(rows, h, decisions_total) for h in HORIZONS}
    measured = [
        r.measured_at
        for r in rows
        if r.measured_at is not None
        and r.run_mode == "live"
        and r.returns_source == "price_series"
        and r.p_outperform is not None
    ]
    return {
        "definitions": DEFINITIONS,
        "computed_at": computed_at.isoformat(),
        "data_as_of": max(measured).isoformat() if measured else None,
        "decisions_in_record": decisions_total,
        "primary_horizon": PRIMARY_HORIZON,
        "sample_size": horizons[PRIMARY_HORIZON]["n"],
        "bootstrap": {"resamples": 2000, "seed": 20260101, "confidence": 0.95},
        "log_loss_eps": LOG_LOSS_EPS,
        "horizons": horizons,
    }


class TrackRecordScoringService:
    def __init__(self, *, repo: TrackRecordRepository | None = None) -> None:
        self._repo = repo or TrackRecordRepository()

    async def compute_and_store(
        self, session: AsyncSession, org_id: UUID, *, now: datetime | None = None
    ) -> TrackRecordSnapshot:
        await set_org_context(session, org_id)
        computed_at = now or datetime.now(UTC)
        rows = await self._repo.scoring_rows(session, org_id)
        payload = build_snapshot(rows, computed_at=computed_at)
        data_as_of = payload["data_as_of"]
        snapshot = TrackRecordSnapshot(
            id=uuid4(),
            org_id=org_id,
            computed_at=computed_at,
            data_as_of=datetime.fromisoformat(data_as_of) if data_as_of else None,
            sample_size=int(payload["sample_size"]),
            payload=payload,
        )
        await self._repo.insert_snapshot(session, snapshot)
        return snapshot

    async def latest(self, session: AsyncSession, org_id: UUID) -> dict[str, Any] | None:
        await set_org_context(session, org_id)
        snapshot = await self._repo.latest_snapshot(session, org_id)
        if snapshot is None:
            return None
        return {
            "computed_at": snapshot.computed_at.isoformat(),
            "data_as_of": snapshot.data_as_of.isoformat() if snapshot.data_as_of else None,
            "sample_size": snapshot.sample_size,
            "snapshot": snapshot.payload,
        }
