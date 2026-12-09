"""Track record against Postgres: append-only triggers, RLS, chain, scoring, endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from quorum.config import get_settings
from quorum.domain.errors import PermissionDeniedError
from quorum.domain.models import Organization
from quorum.domain.track_record import FINALIZATION_SOURCE
from quorum.infra.db import set_org_context
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.outcome import OutcomeRepository
from quorum.repositories.track_record import TrackRecordRepository
from quorum.services.analysis_service import AnalysisService
from quorum.services.ingestion_service import IngestionService
from quorum.services.track_record_scoring import TrackRecordScoringService
from quorum.services.track_record_service import TrackRecordService
from quorum.workers.tasks import DEFAULT_SOURCES, _build_orchestrator
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.integration

_PROBE_ROLE = "quorum_rls_probe"
BATCH = "2026-W50"
UNIVERSE = "1.0.0"


async def _make_decision(
    factory: async_sessionmaker[AsyncSession],
    org_id: UUID,
    *,
    ticker: str,
    p: float | None = 0.6,
    mode: str = "live",
    source: str | None = FINALIZATION_SOURCE,
    action: str = "buy",
    decided_at: datetime | None = None,
) -> UUID:
    """A completed run plus its decision, as the finalize path would leave them."""
    async with factory() as session:
        await set_org_context(session, org_id)
        run = await AnalysisRunRepository().create(
            session, org_id=org_id, ticker_symbol=ticker, config={}, mode=mode
        )
        repo = DecisionRepository()
        decision = await repo.create(
            session,
            org_id=org_id,
            analysis_run_id=run.id,
            ticker=ticker,
            action=action,
            conviction=0.6,
            thesis_summary="t",
            decided_at=decided_at,
        )
        await repo.set_forecast(
            session,
            decision.id,
            p_outperform=p,
            flags=[] if p is not None else ["missing"],
            finalization_source=source,
        )
        await session.commit()
        return run.id


async def _record(
    factory: async_sessionmaker[AsyncSession], org_id: UUID, run_id: UUID, batch: str = BATCH
):
    service = TrackRecordService()
    async with factory() as session:
        entry = await service.record_decision(
            session, org_id, run_id, batch_id=batch, universe_version=UNIVERSE
        )
        await session.commit()
        return entry


@pytest_asyncio.fixture
async def probe_role(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await session.execute(
            text(
                f"""
                DO $$ BEGIN
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{_PROBE_ROLE}') THEN
                        CREATE ROLE {_PROBE_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
                    END IF;
                END $$
                """
            )
        )
        await session.execute(
            text(f"GRANT SELECT ON track_record_entries, track_record_batches TO {_PROBE_ROLE}")
        )
        await session.commit()


# --- decisions carry the forecast ------------------------------------------------------
@pytest.mark.asyncio
async def test_forecast_is_persisted_and_write_once(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    run_id = await _make_decision(session_factory, org_a.id, ticker="AAPL", p=0.61)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        repo = DecisionRepository()
        decision = await repo.get_by_run_id(session, run_id)
        assert decision is not None
        assert decision.p_outperform == pytest.approx(0.61)
        assert decision.finalization_source == FINALIZATION_SOURCE
        await repo.set_forecast(
            session, decision.id, p_outperform=0.01, flags=["x"], finalization_source="other"
        )
        assert decision.p_outperform == pytest.approx(0.61)
        assert decision.finalization_source == FINALIZATION_SOURCE


@pytest.mark.asyncio
async def test_out_of_range_forecast_is_rejected_by_the_database(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    with pytest.raises(DBAPIError):
        await _make_decision(session_factory, org_a.id, ticker="AAPL", p=1.5)


# --- append-only -----------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE track_record_entries SET p_outperform = 0.99",
        "DELETE FROM track_record_entries",
        "TRUNCATE track_record_entries",
        "UPDATE track_record_batches SET digest = 'x'",
        "DELETE FROM track_record_batches",
        "UPDATE track_record_snapshots SET sample_size = 0",
        "DELETE FROM track_record_snapshots",
    ],
)
async def test_database_rejects_mutation_of_the_record(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization, statement: str
) -> None:
    run_id = await _make_decision(session_factory, org_a.id, ticker="AAPL")
    assert await _record(session_factory, org_a.id, run_id, batch=f"B{uuid4().hex[:6]}")
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await TrackRecordService().seal_batch(
            session, org_a.id, batch_id=f"S{uuid4().hex[:6]}", universe_version=UNIVERSE
        )
        await TrackRecordScoringService().compute_and_store(session, org_a.id)
        await session.commit()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text(statement))


# --- chain, batches, verification ------------------------------------------------------
@pytest.mark.asyncio
async def test_entries_chain_and_batches_seal_and_verify(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    service = TrackRecordService()
    for ticker in ("AAPL", "MSFT", "NVDA"):
        run_id = await _make_decision(session_factory, org_a.id, ticker=ticker, p=0.55)
        assert await _record(session_factory, org_a.id, run_id, batch="2026-W50") is not None
    run_id = await _make_decision(session_factory, org_a.id, ticker="JPM", p=0.45, action="sell")
    await _record(session_factory, org_a.id, run_id, batch="2026-W51")

    async with session_factory() as session:
        first = await service.seal_batch(
            session, org_a.id, batch_id="2026-W50", universe_version=UNIVERSE, missing_tickers=["X"]
        )
        again = await service.seal_batch(
            session, org_a.id, batch_id="2026-W50", universe_version=UNIVERSE
        )
        second = await service.seal_batch(
            session, org_a.id, batch_id="2026-W51", universe_version=UNIVERSE
        )
        await session.commit()
        assert again.id == first.id
        assert (first.entry_count, second.entry_count) == (3, 1)
        assert second.prev_digest == first.digest
        assert first.missing_tickers == ["X"]

    async with session_factory() as session:
        report = await service.verify(session, org_a.id)
        assert report["ok"], report
        assert report["entries"]["checked"] == 4
        entries, batches = await service.export_rows(session, org_a.id)
        assert [e["seq"] for e in entries] == [1, 2, 3, 4]
        assert entries[0]["prev_hash"] == "0" * 64
        assert entries[1]["prev_hash"] == entries[0]["entry_hash"]
        assert entries[0]["model_routes"]["source"] in {"static_tier_map", "run_config"}


@pytest.mark.asyncio
async def test_a_ticker_is_recorded_once_per_batch(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    first = await _make_decision(session_factory, org_a.id, ticker="AAPL")
    second = await _make_decision(session_factory, org_a.id, ticker="AAPL")
    assert await _record(session_factory, org_a.id, first, batch="2026-W52") is not None
    with pytest.raises(DBAPIError):
        await _record(session_factory, org_a.id, second, batch="2026-W52")
    async with session_factory() as session:
        assert await TrackRecordService().is_recorded(session, org_a.id, "2026-W52", "AAPL")


@pytest.mark.asyncio
async def test_ineligible_runs_are_never_recorded(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    stub = await _make_decision(session_factory, org_a.id, ticker="AAPL", mode="stub")
    degraded = await _make_decision(session_factory, org_a.id, ticker="MSFT", mode="degraded")
    human = await _make_decision(session_factory, org_a.id, ticker="NVDA", source=None)
    for run_id in (stub, degraded, human):
        assert await _record(session_factory, org_a.id, run_id, batch="2026-W49") is None
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        assert await TrackRecordRepository().count_entries(session, org_a.id) == 0


# --- RLS -------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_track_record_tables_are_isolated_by_org(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    probe_role: None,
) -> None:
    service = TrackRecordService()
    run_a = await _make_decision(session_factory, org_a.id, ticker="AAPL")
    run_b = await _make_decision(session_factory, org_b.id, ticker="MSFT")
    await _record(session_factory, org_a.id, run_a)
    await _record(session_factory, org_b.id, run_b)
    async with session_factory() as session:
        await service.seal_batch(session, org_a.id, batch_id=BATCH, universe_version=UNIVERSE)
        await session.commit()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await session.execute(text(f"SET LOCAL ROLE {_PROBE_ROLE}"))
        tickers = (await session.execute(text("SELECT ticker FROM track_record_entries"))).all()
        batches = (await session.execute(text("SELECT org_id FROM track_record_batches"))).all()
    assert [t[0] for t in tickers] == ["AAPL"]
    assert {b[0] for b in batches} == {org_a.id}

    async with session_factory() as session:
        await set_org_context(session, org_b.id)
        await session.execute(text(f"SET LOCAL ROLE {_PROBE_ROLE}"))
        tickers = (await session.execute(text("SELECT ticker FROM track_record_entries"))).all()
        batches = (await session.execute(text("SELECT org_id FROM track_record_batches"))).all()
    assert [t[0] for t in tickers] == ["MSFT"]
    assert batches == []


# --- scoring over real outcome rows ------------------------------------------------------
@pytest.mark.asyncio
async def test_nightly_snapshot_scores_only_live_price_series_outcomes(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    outcomes = OutcomeRepository()
    long_ago = datetime.now(UTC) - timedelta(days=120)
    cases = [
        ("AAPL", 0.7, 0.10, 0.02, "live", "price_series"),  # outperformed
        ("MSFT", 0.3, -0.04, 0.01, "live", "price_series"),  # underperformed
        ("NVDA", 0.8, 0.10, 0.00, "live", "stub"),  # stub outcome: excluded
    ]
    for ticker, p, realized, bench, mode, source in cases:
        run_id = await _make_decision(
            session_factory, org_a.id, ticker=ticker, p=p, mode=mode, decided_at=long_ago
        )
        assert await _record(session_factory, org_a.id, run_id, batch=f"W-{ticker}")
        async with session_factory() as session:
            await set_org_context(session, org_a.id)
            decision = await DecisionRepository().get_by_run_id(session, run_id)
            assert decision is not None
            await outcomes.create(
                session,
                org_id=org_a.id,
                decision_id=decision.id,
                horizon="3m",
                realized_return=realized,
                benchmark_return=bench,
                was_correct=realized > bench,
                benchmark_symbol="SPY",
                returns_source=source,
            )
            await session.commit()

    service = TrackRecordScoringService()
    async with session_factory() as session:
        assert await service.latest(session, org_a.id) is None
        snapshot = await service.compute_and_store(session, org_a.id)
        await session.commit()
    assert snapshot.sample_size == 2
    block = snapshot.payload["horizons"]["3m"]
    assert block["exclusions"]["stub_outcome"] == 1
    assert block["metrics"]["brier"] == pytest.approx((0.09 + 0.09) / 2)
    assert snapshot.data_as_of is not None
    async with session_factory() as session:
        latest = await service.latest(session, org_a.id)
    assert latest is not None
    assert latest["sample_size"] == 2
    assert latest["data_as_of"] is not None


# --- auto-finalize guard and the full stub path --------------------------------------------
@pytest.mark.asyncio
async def test_auto_finalize_refuses_outside_the_track_record_org(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = await _make_decision(session_factory, org_b.id, ticker="AAPL")
    monkeypatch.setenv("TRACK_RECORD_ORG_ID", str(org_a.id))
    get_settings.cache_clear()
    async with session_factory() as session:
        with pytest.raises(PermissionDeniedError):
            await AnalysisService(settings=get_settings()).auto_finalize_run(
                session, org_b.id, run_id
            )
    monkeypatch.delenv("TRACK_RECORD_ORG_ID")
    get_settings.cache_clear()
    async with session_factory() as session:
        with pytest.raises(PermissionDeniedError):
            await AnalysisService(settings=get_settings()).auto_finalize_run(
                session, org_a.id, run_id
            )


@pytest.mark.asyncio
async def test_stub_run_auto_finalizes_with_labeled_forecast_and_stays_out_of_the_record(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    analysis_stub_env: None,
    ingestion_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRACK_RECORD_ORG_ID", str(org_a.id))
    get_settings.cache_clear()
    service = AnalysisService(settings=get_settings())
    async with session_factory() as session:
        run_id, _ = await service.create_run(session, org_a.id, "AAPL", source="track_record")
        await IngestionService(orchestrator=_build_orchestrator()).ingest_ticker(
            session, org_a.id, "AAPL", DEFAULT_SOURCES, run_id=uuid4()
        )
        await session.commit()
        run = await service.execute_run(session, org_a.id, run_id)
        assert run.status == "awaiting_review"
        finalized = await service.auto_finalize_run(session, org_a.id, run_id)
        await session.commit()
    assert finalized.status == "completed"
    assert finalized.mode == "stub"

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision = await DecisionRepository().get_by_run_id(session, run_id)
    assert decision is not None
    assert decision.finalization_source == FINALIZATION_SOURCE
    assert decision.p_outperform is not None
    assert 0.0 <= decision.p_outperform <= 1.0
    assert "stub" in decision.p_outperform_flags
    assert decision.thesis_summary.startswith("[STUB]")

    assert await _record(session_factory, org_a.id, run_id) is None


# --- API surfaces ------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_journal_exposes_p_outperform(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a,
    user_a_clerk_sub,
    membership_a,
) -> None:
    from quorum.domain.enums import Role

    from tests.conftest import dev_auth_header

    await _make_decision(session_factory, org_a.id, ticker="AAPL", p=0.64)
    response = await async_client.get(
        "/api/v1/journal/decisions",
        headers=dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub),
    )
    assert response.status_code == 200
    decision = response.json()["items"][0]["decision"]
    assert decision["p_outperform"] == pytest.approx(0.64)
    assert decision["p_outperform_flags"] == []
    assert decision["finalization_source"] == FINALIZATION_SOURCE


@pytest.mark.asyncio
async def test_internal_snapshot_and_verify_endpoints_need_the_cron_secret(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    monkeypatch.setenv("TRACK_RECORD_ORG_ID", str(org_a.id))
    get_settings.cache_clear()
    snapshot_path = "/api/v1/internal/track-record/snapshot"
    assert (await async_client.get(snapshot_path)).status_code == 401
    assert (
        await async_client.get(snapshot_path, headers={"X-Cron-Secret": "wrong"})
    ).status_code == 401
    headers = {"X-Cron-Secret": "s3cret"}
    assert (await async_client.get(snapshot_path, headers=headers)).status_code == 404

    async with session_factory() as session:
        await TrackRecordScoringService().compute_and_store(session, org_a.id)
        await session.commit()
    body = (await async_client.get(snapshot_path, headers=headers)).json()
    assert body["sample_size"] == 0
    assert "data_as_of" in body
    assert body["snapshot"]["definitions"] == "docs/TRACK_RECORD.md"

    verify = await async_client.get("/api/v1/internal/track-record/verify", headers=headers)
    assert verify.status_code == 200
    assert verify.json()["ok"] is True
