"""Repro tests for the 09/12/2026 browser QA pass (defects D1, D3, D4, D6, D13).

Every test here encodes the *correct* behaviour and is marked
``xfail(strict=True)`` while the defect exists. Strict means the suite goes red
the moment a fix lands, so the fixing commit must delete the marker — the test
then becomes a normal regression test. Run ``pytest --runxfail`` to see the raw
failures.

Unit tests need no services. Tests marked ``integration`` need DATABASE_URL.
"""

from __future__ import annotations

import math
import sys
import types
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from quorum.agents.state import ClaimOutput, DebateRound
from quorum.domain.outcome_scoring import OutcomeResult, score_outcome
from quorum.services.analysis_hitl import HumanResumeInput, build_human_final_decision
from quorum.services.analysis_persistence import AnalysisPersistence
from quorum.services.memory_service import (
    _build_lesson_text,
    _resolve_return,
)

NAN = float("nan")


def _xfail(defect: str, why: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(strict=True, reason=f"{defect} repro (QA 09/12/2026): {why}")


# ---------------------------------------------------------------------------
# D1 — NaN benchmark scored as MISS
# ---------------------------------------------------------------------------


def test_d1_yfinance_nan_close_is_not_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    import pandas as pd
    from quorum.services.ingestion_service import _fetch_yfinance_ohlcv_sync

    frame = pd.DataFrame(
        {
            "Open": [100.0, NAN, 102.0],
            "High": [101.0, NAN, 103.0],
            "Low": [99.0, NAN, 101.0],
            "Close": [100.5, NAN, 102.5],
            "Volume": [1000, 0, 1200],
        },
        index=pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04"]),
    )
    fake_yf = types.ModuleType("yfinance")
    fake_yf.Ticker = lambda _symbol: SimpleNamespace(history=lambda **_kw: frame)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yfinance", fake_yf)

    rows = _fetch_yfinance_ohlcv_sync(uuid4(), uuid4(), "SPY")

    assert all(math.isfinite(r["close"]) for r in rows), rows


def test_d1_resolve_return_rejects_nan() -> None:
    value, source = _resolve_return(NAN, "SPY", "1w", kind="benchmark")
    assert not (source == "price_series" and math.isnan(value))


@pytest.mark.parametrize(
    ("action", "realized", "benchmark"),
    [
        ("buy", 0.10, NAN),  # the TATASTEEL case from /journal/8c764f28…
        ("sell", -0.05, NAN),
        ("hold", 0.01, NAN),
        ("buy", NAN, 0.01),
    ],
)
def test_d1_non_finite_input_is_not_scored_as_miss(
    action: str, realized: float, benchmark: float
) -> None:
    assert score_outcome(action, realized, benchmark) is OutcomeResult.UNSCORED


def test_d1_finite_inputs_still_scored() -> None:
    """Guard: the existing rule for finite inputs (not a repro, must stay green)."""
    assert score_outcome("buy", 0.10, 0.0) is OutcomeResult.CORRECT
    assert score_outcome("buy", -0.02, 0.0) is OutcomeResult.MISS
    assert score_outcome("sell", -0.05, 0.0) is OutcomeResult.CORRECT


def test_d1_lesson_text_has_no_nan() -> None:
    decision = SimpleNamespace(
        ticker="TATASTEEL", action="buy", conviction=0.68, thesis_summary="Steel cycle."
    )
    outcome = SimpleNamespace(
        horizon="1w", realized_return=0.10, benchmark_return=NAN, was_correct=False
    )
    text = _build_lesson_text(decision, [outcome])
    assert "nan" not in text.lower(), text


# ---------------------------------------------------------------------------
# D4 — thesis truncated mid-word after HITL
# ---------------------------------------------------------------------------


def _words(prefix: str, n: int) -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def _assert_clean_shortening(full: str, shown: str) -> None:
    """Either the full text, or a word-boundary prefix ending in an ellipsis."""
    if shown == full:
        return
    assert shown.endswith("…"), f"cut without ellipsis: …{shown[-40:]!r}"
    body = shown[:-1].rstrip()
    assert full.startswith(body)
    assert full[len(body)] == " ", f"cut mid-word: …{body[-30:]!r}"


@_xfail("D4", "bull/bear sliced to 400 chars, then the joined thesis sliced to 500")
def test_d4_hitl_approval_keeps_full_bull_and_bear() -> None:
    bull = _words("bullword", 120)  # ~1,200 chars
    bear = _words("bearword", 120)
    decision = build_human_final_decision(
        HumanResumeInput(action="buy", conviction=0.68),
        {"bull_thesis": bull, "bear_thesis": bear},
    )
    assert bull in decision.investment_thesis
    assert bear in decision.investment_thesis
    _assert_clean_shortening(decision.investment_thesis, decision.executive_summary)


@_xfail("D4", "lesson slices thesis_summary[:300] mid-word")
def test_d4_lesson_thesis_not_cut_mid_word() -> None:
    thesis = _words("thesisword", 60)  # ~700 chars
    decision = SimpleNamespace(
        ticker="TATASTEEL", action="buy", conviction=0.68, thesis_summary=thesis
    )
    text = _build_lesson_text(decision, [])
    shown = text.split("): ", 1)[1].rsplit(". Outcomes:", 1)[0]
    _assert_clean_shortening(thesis, shown)


# ---------------------------------------------------------------------------
# D3 — debate/risk claims persisted twice
# ---------------------------------------------------------------------------


class _RecordingClaimRepo:
    def __init__(self) -> None:
        self.created: list[Any] = []

    async def create_batch(self, _session: Any, rows: list[Any]) -> list[Any]:
        for row in rows:
            row.id = uuid4()
        self.created.extend(rows)
        return rows

    async def link_evidence(self, *_a: Any, **_kw: Any) -> None:
        return None


@_xfail("D3", "node returns claims both top-level and inside its DebateRound; both persisted")
@pytest.mark.asyncio
async def test_d3_debate_node_claims_persisted_once() -> None:
    claims = [
        ClaimOutput(
            text=f"Bull point {i}",
            stance="bullish",
            confidence=0.7,
            evidence_ids=[str(uuid4())],
            agent="bull_researcher",
        )
        for i in range(3)
    ]
    # Same shape bull_researcher_node / bear / risk nodes return (debate.py:111-118).
    update = {
        "bull_thesis": "Bull thesis.",
        "claims": claims,
        "debate_transcripts": [
            DebateRound(round_number=1, agent="bull_researcher", summary="x", claims=claims)
        ],
    }
    claim_repo = _RecordingClaimRepo()
    persistence = AnalysisPersistence(
        claim_repo=claim_repo,  # type: ignore[arg-type]
        step_repo=SimpleNamespace(append_step=AsyncMock()),  # type: ignore[arg-type]
        debate_repo=SimpleNamespace(append_transcript=AsyncMock()),  # type: ignore[arg-type]
    )

    await persistence.persist_node_update(
        AsyncMock(),
        org_id=uuid4(),
        run_id=uuid4(),
        node_name="bull_researcher",
        step_order=6,
        update=update,
    )

    assert len(claim_repo.created) == len(claims)


# ---------------------------------------------------------------------------
# D6 — step timestamps
# ---------------------------------------------------------------------------


@_xfail("D6", "/timeline drops agent_steps.completed_at, so the UI parses the UUID as epoch ms")
@pytest.mark.asyncio
async def test_d6_timeline_exposes_step_completed_at() -> None:
    from quorum.services.analysis_service import AnalysisService

    org_id = uuid4()
    run_id = uuid4()
    done = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)
    steps = [
        SimpleNamespace(
            id=UUID("12345678-0000-4000-8000-000000000000"),
            agent_name=name,
            step_order=order,
            status="completed",
            output={},
            completed_at=done + timedelta(seconds=order),
        )
        for order, name in enumerate(["fundamentals_analyst", "sentiment_analyst"], start=1)
    ]
    service = AnalysisService(
        run_repo=SimpleNamespace(  # type: ignore[arg-type]
            get_by_id=AsyncMock(
                return_value=SimpleNamespace(org_id=org_id, status="completed", conviction=0.68)
            )
        ),
        step_repo=SimpleNamespace(list_by_run=AsyncMock(return_value=steps)),  # type: ignore[arg-type]
        debate_repo=SimpleNamespace(list_by_run=AsyncMock(return_value=[])),  # type: ignore[arg-type]
    )

    events = await service.get_run_timeline(AsyncMock(), org_id, run_id)

    step_events = [e for e in events or [] if e["type"] == "agent_step"]
    assert [e.get("completed_at") for e in step_events] == [
        s.completed_at.isoformat() for s in steps
    ]


# ---------------------------------------------------------------------------
# D13 — horizons ordered 1m, 1w, 3m
# ---------------------------------------------------------------------------


@pytest.mark.integration
@_xfail("D13", "outcomes ORDER BY horizon string sorts 1m < 1w < 3m")
@pytest.mark.asyncio
async def test_d13_decision_detail_orders_horizons_by_duration(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role
    from quorum.domain.models import AnalysisRun, Decision, Outcome
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id, ticker_symbol="MSFT", status="completed", prompt_version="v1"
        )
        session.add(run)
        await session.flush()
        decision = Decision(
            org_id=org_a.id,
            analysis_run_id=run.id,
            ticker="MSFT",
            action="buy",
            conviction=0.7,
            thesis_summary="t",
            decided_at=datetime.now(UTC) - timedelta(days=100),
        )
        session.add(decision)
        await session.flush()
        for horizon in ("3m", "1w", "1m"):
            session.add(
                Outcome(
                    org_id=org_a.id,
                    decision_id=decision.id,
                    horizon=horizon,
                    realized_return=0.05,
                    benchmark_return=0.01,
                    was_correct=True,
                    measured_at=datetime.now(UTC),
                )
            )
        await session.commit()
        decision_id = decision.id

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    response = await async_client.get(f"/api/v1/journal/decisions/{decision_id}", headers=headers)
    assert response.status_code == 200
    assert [o["horizon"] for o in response.json()["outcomes"]] == ["1w", "1m", "3m"]


# ---------------------------------------------------------------------------
# D1 (integration) — NaN outcome counted in hit-rate denominators
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_d1_calibration_excludes_nan_benchmark(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role
    from quorum.domain.models import AnalysisRun, Decision, Outcome
    from quorum.infra.db import set_org_context

    from tests.conftest import dev_auth_header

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
        # 1w: what production stored — NaN benchmark scored as a miss.
        session.add(
            Outcome(
                org_id=org_a.id,
                decision_id=decision.id,
                horizon="1w",
                realized_return=0.10,
                benchmark_return=NAN,
                was_correct=False,
                measured_at=datetime.now(UTC),
            )
        )
        # 3m: stub-sourced returns — excluded from hit rates (decision 09/12/2026).
        session.add(
            Outcome(
                org_id=org_a.id,
                decision_id=decision.id,
                horizon="3m",
                realized_return=-0.05,
                benchmark_return=0.01,
                returns_source="stub",
                was_correct=False,
                measured_at=datetime.now(UTC),
            )
        )
        # 1m: a genuinely scored hit.
        session.add(
            Outcome(
                org_id=org_a.id,
                decision_id=decision.id,
                horizon="1m",
                realized_return=0.08,
                benchmark_return=0.02,
                was_correct=True,
                measured_at=datetime.now(UTC),
            )
        )
        await session.commit()

    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    body = (await async_client.get("/api/v1/journal/calibration", headers=headers)).json()
    assert body["total_outcomes"] == 3
    assert body["scored_outcomes"] == 1
    assert body["unscored_outcomes"] == 2
    assert body["correct_outcomes"] == 1
    assert body["hit_rate"] == 1.0
    assert body["rolling_30d_accuracy"] == 1.0
    assert body["by_horizon"] == {"1m": 1.0}
