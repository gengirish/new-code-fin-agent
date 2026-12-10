"""scripts/audit_outcomes.py against a seeded local DB (QA defect D1)."""

from __future__ import annotations

import importlib.util
import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_outcomes.py"


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location("audit_outcomes", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module at class creation
    spec.loader.exec_module(module)
    return module


@pytest.mark.asyncio
async def test_audit_reports_nan_outcome_and_corrected_rates(
    session_factory: Any, org_a: Any
) -> None:
    from quorum.domain.models import AnalysisRun, Decision, Outcome, PriceSeries, Ticker
    from quorum.infra.db import set_org_context

    nan = float("nan")
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="TATASTEEL", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="TATASTEEL",
            action="buy",
            conviction=0.68,
            thesis_summary="t",
            decided_at=datetime.now(UTC) - timedelta(days=40),
        )
        session.add(decision)
        await session.flush()
        now = datetime.now(UTC)
        session.add_all(
            [
                # Production shape: stub realized (+10.0%) vs NaN SPY benchmark → MISS.
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon="1w",
                    realized_return=0.10,
                    benchmark_return=nan,
                    benchmark_symbol="SPY",
                    returns_source="stub",
                    was_correct=False,
                    measured_at=now,
                ),
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon="1m",
                    realized_return=0.08,
                    benchmark_return=0.02,
                    benchmark_symbol="SPY",
                    returns_source="price_series",
                    was_correct=True,
                    measured_at=now,
                ),
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon="3m",
                    realized_return=-0.05,
                    benchmark_return=0.01,
                    benchmark_symbol="SPY",
                    returns_source="stub",
                    was_correct=False,
                    measured_at=now,
                ),
            ]
        )
        spy = Ticker(org_id=org_a.id, symbol="SPY")
        session.add(spy)
        await session.flush()
        session.add(
            PriceSeries(org_id=org_a.id, ticker_id=spy.id, date=date(2026, 11, 3), close=nan)
        )
        await session.commit()

    report = await _load_script().audit(os.environ["DATABASE_URL"])
    org = next(o for o in report["orgs"] if o["org_id"] == str(org_a.id))

    assert org["outcomes"] == 3
    assert org["non_finite"] == 1
    assert org["current"]["hit_rate"] == round(1 / 3, 4)
    assert org["nan_unscored"]["hit_rate"] == 0.5
    assert org["nan_unscored"]["by_horizon"] == {"1m": "1/1", "3m": "0/1"}
    assert org["nan_and_stub_unscored"]["hit_rate"] == 1.0
    [row] = org["non_finite_rows"]
    assert (row["ticker"], row["horizon"], row["benchmark"], row["stored_result"]) == (
        "TATASTEEL",
        "1w",
        "—",
        "MISS",
    )
    assert any(r["symbol"] == "SPY" and r["rows"] == 1 for r in report["price_series_nan"])
