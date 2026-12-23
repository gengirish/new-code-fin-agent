"""Live runs must not load the placeholder evidence sources wrote before D10.

Production MSFT runs loaded 108 stored "[STUB]" posts and filings each, cited them in
bullish sentiment claims, and were marked degraded every day.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from quorum.domain.data_quality import (
    LABELLED_DEMO_STUB_REASONS,
    derive_run_mode,
    stub_reasons_allowed,
    summarize_evidence_quality,
)
from quorum.domain.models import AnalysisRun, Evidence, IngestionRun, Organization
from quorum.infra.db import set_org_context
from quorum.repositories.evidence import EvidenceRepository
from quorum.services.analysis_service import AnalysisService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

OLD = datetime(2026, 12, 13, 12, tzinfo=UTC)


def test_live_runs_allow_only_the_labelled_demo_vendor() -> None:
    assert stub_reasons_allowed(ingestion_stub=False) == LABELLED_DEMO_STUB_REASONS
    assert stub_reasons_allowed(ingestion_stub=True) is None


async def _seed(session: AsyncSession, org: Organization, ticker: str) -> None:
    await set_org_context(session, org.id)
    ingestion = IngestionRun(org_id=org.id, ticker_symbol=ticker, status="completed")
    session.add(ingestion)
    await session.flush()

    def ev(ref: str, source_type: str, metadata: dict, retrieved_at: datetime) -> Evidence:
        return Evidence(
            org_id=org.id,
            run_id=ingestion.id,
            source_type=source_type,
            source_ref=ref,
            content=ref,
            metadata_=metadata,
            retrieved_at=retrieved_at,
        )

    session.add_all(
        [
            ev("real_quote", "yahoo_finance", {"price": 1.0}, OLD - timedelta(days=1)),
            ev("flag_false", "news", {"stub": False}, OLD - timedelta(days=1)),
            # Pre-D10 placeholders, newer than the real rows.
            ev(
                "old_social_stub",
                "social",
                {"stub": True, "stub_reason": "no_social_posts"},
                OLD,
            ),
            ev(
                "old_filing_stub",
                "sec_edgar",
                {"stub": True, "stub_reason": "no_filings_in_window"},
                OLD,
            ),
            ev("string_flag_stub", "news", {"stub": "true", "stub_reason": "no_headlines"}, OLD),
            ev(
                "demo_vendor",
                "mock_vendor",
                {"stub": True, "stub_reason": "mock_vendor_demo"},
                OLD,
            ),
        ]
    )
    await session.commit()


@pytest.mark.asyncio
async def test_live_list_drops_stale_stubs_but_keeps_the_demo_vendor(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"STB{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(
            session, org_a.id, ticker, stub_reasons=stub_reasons_allowed(ingestion_stub=False)
        )

    assert {row.source_ref for row in rows} == {"real_quote", "flag_false", "demo_vendor"}


@pytest.mark.asyncio
async def test_stale_stubs_no_longer_degrade_a_live_run(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"STB{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(
            session, org_a.id, ticker, stub_reasons=()
        )

    quality = summarize_evidence_quality(
        {"source_type": r.source_type, "metadata": r.metadata_} for r in rows
    )
    assert quality["stub_evidence_count"] == 0
    assert derive_run_mode(llm_stub=False, data_quality=quality) == "live"


@pytest.mark.asyncio
async def test_dropped_stubs_do_not_take_places_under_the_limit(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"STB{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(
            session, org_a.id, ticker, limit=2, stub_reasons=()
        )

    # The four stub rows are the newest; filtered after the limit, none would be left.
    assert {row.source_ref for row in rows} == {"real_quote", "flag_false"}


@pytest.mark.asyncio
async def test_without_stub_reasons_every_row_loads(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"STB{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(session, org_a.id, ticker)

    assert len(rows) == 6


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ingestion_stub", "expected"),
    [("", LABELLED_DEMO_STUB_REASONS), ("1", None)],
)
async def test_execute_run_loads_stubs_only_in_ingestion_stub_mode(
    monkeypatch: pytest.MonkeyPatch, ingestion_stub: str, expected: Any
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", ingestion_stub)
    service = AnalysisService()
    run = AnalysisRun(
        id=uuid4(),
        org_id=uuid4(),
        ticker_symbol="MSFT",
        status="pending",
        mode="live",
        prompt_version="v1",
        config={},
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    service._run_repo.update_status = AsyncMock(return_value=run)
    service._evidence_repo.list_for_ticker = AsyncMock(return_value=[])
    service._memory_service.retrieve_relevant_lessons = AsyncMock(return_value=[])
    service._get_redis = lambda: None
    service._stream_graph = AsyncMock(side_effect=RuntimeError("stop after evidence"))

    with (
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=MagicMock()),
        ),
        pytest.raises(RuntimeError, match="stop after evidence"),
    ):
        await service.execute_run(AsyncMock(), run.org_id, run.id)

    call = service._evidence_repo.list_for_ticker.await_args
    assert call.kwargs["stub_reasons"] == expected
