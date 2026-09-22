"""Point-in-time evidence: a past-dated run must not see evidence published later."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from quorum.domain.evidence_time import (
    end_of_day_utc,
    evidence_published_at,
    is_known_as_of,
    parse_timestamp,
)
from quorum.domain.models import AnalysisRun, Evidence, IngestionRun, Organization
from quorum.infra.db import set_org_context
from quorum.repositories.evidence import EvidenceRepository
from quorum.services.analysis_helpers import run_evidence_as_of
from quorum.services.analysis_service import AnalysisService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

AS_OF = end_of_day_utc(date(2025, 6, 30))
RETRIEVED = datetime(2026, 9, 1, 12, tzinfo=UTC)


# --- pure helper ------------------------------------------------------------


@pytest.mark.parametrize(
    ("source_type", "metadata", "expected"),
    [
        ("news", {"published_at": "2025-06-29T14:00:00Z"}, datetime(2025, 6, 29, 14, tzinfo=UTC)),
        (
            "news",
            {"published_at_raw": "Mon, 30 Jun 2025 08:00:00 GMT"},
            datetime(2025, 6, 30, 8, tzinfo=UTC),
        ),
        ("social", {"posted_at": "2025-07-01T00:00:00+00:00"}, datetime(2025, 7, 1, tzinfo=UTC)),
        ("social", {"created_utc": 1_700_000_000}, datetime.fromtimestamp(1_700_000_000, UTC)),
        ("sec_edgar", {"filing_date": "2025-05-02"}, datetime(2025, 5, 2, tzinfo=UTC)),
        ("sec_edgar", {"filing_date": ""}, None),
        ("yahoo_finance", {"date": "2025-06-27", "close": 1.0}, datetime(2025, 6, 27, tzinfo=UTC)),
        ("yahoo_finance", {"price": 1.0}, None),
        ("news", {"published_at": "not a date"}, None),
        ("news", {}, None),
    ],
)
def test_evidence_published_at(source_type: str, metadata: dict, expected: Any) -> None:
    assert evidence_published_at(source_type, metadata) == expected


def test_parse_timestamp_normalizes_to_utc() -> None:
    parsed = parse_timestamp("2025-06-30T20:00:00-05:00")
    assert parsed == datetime(2025, 7, 1, 1, tzinfo=UTC)


def test_is_known_as_of_rules() -> None:
    known = {"retrieved_at": RETRIEVED, "as_of": AS_OF}
    # Live run: everything passes.
    assert is_known_as_of(source_type="news", published_at=None, retrieved_at=RETRIEVED, as_of=None)
    # Dated rows judged by publication time; the as-of day is inclusive.
    assert is_known_as_of(
        source_type="news", published_at=datetime(2025, 6, 30, 23, tzinfo=UTC), **known
    )
    assert not is_known_as_of(
        source_type="news", published_at=datetime(2025, 7, 1, tzinfo=UTC), **known
    )
    # Undated news/social is withheld; other undated rows go by fetch time.
    assert not is_known_as_of(source_type="social", published_at=None, **known)
    assert not is_known_as_of(source_type="yahoo_finance", published_at=None, **known)
    early = RETRIEVED.replace(year=2025, month=6, day=1)
    assert is_known_as_of(
        source_type="yahoo_finance", published_at=None, retrieved_at=early, as_of=AS_OF
    )


def test_run_evidence_as_of() -> None:
    past = AnalysisRun(ticker_symbol="AAPL", config={"trade_date": "2025-06-30"})
    assert run_evidence_as_of(past) == AS_OF
    live = AnalysisRun(ticker_symbol="AAPL", config={"trade_date": date.today().isoformat()})
    assert run_evidence_as_of(live) is None
    assert run_evidence_as_of(AnalysisRun(ticker_symbol="AAPL", config={})) is None


# --- repository (Postgres) ----------------------------------------------------


async def _seed(session: AsyncSession, org: Organization, ticker: str) -> dict[str, Evidence]:
    await set_org_context(session, org.id)
    run = IngestionRun(org_id=org.id, ticker_symbol=ticker, status="completed")
    session.add(run)
    await session.flush()

    def ev(ref: str, source_type: str, metadata: dict, *, column: bool = True, **kw: Any):
        return Evidence(
            org_id=org.id,
            run_id=run.id,
            source_type=source_type,
            source_ref=ref,
            content=ref,
            metadata_=metadata,
            retrieved_at=kw.get("retrieved_at", RETRIEVED),
            published_at=evidence_published_at(source_type, metadata) if column else None,
        )

    rows = {
        "old_news": ev("old_news", "news", {"published_at": "2025-06-15T10:00:00Z"}),
        "future_news": ev("future_news", "news", {"published_at": "2025-08-01T10:00:00Z"}),
        "undated_news": ev("undated_news", "news", {}),
        "old_filing": ev("old_filing", "sec_edgar", {"filing_date": "2025-06-30"}),
        "future_filing": ev("future_filing", "sec_edgar", {"filing_date": "2025-07-01"}),
        # Column not yet populated: the repository falls back to metadata.
        "legacy_future_social": ev(
            "legacy_future_social", "social", {"posted_at": "2025-09-01T00:00:00Z"}, column=False
        ),
        "legacy_old_social": ev(
            "legacy_old_social", "social", {"posted_at": "2025-06-01T00:00:00Z"}, column=False
        ),
        "live_quote": ev("live_quote", "yahoo_finance", {"price": 1.0}),
        "old_quote": ev(
            "old_quote",
            "yahoo_finance",
            {"price": 1.0},
            retrieved_at=datetime(2025, 6, 30, 21, tzinfo=UTC),
        ),
    }
    session.add_all(rows.values())
    await session.commit()
    return rows


@pytest.mark.asyncio
async def test_past_dated_list_excludes_future_and_undated_news(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"PIT{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(session, org_a.id, ticker, as_of=AS_OF)

    assert {row.source_ref for row in rows} == {
        "old_news",
        "old_filing",
        "legacy_old_social",
        "old_quote",
    }


@pytest.mark.asyncio
async def test_live_list_is_unfiltered(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> None:
    ticker = f"PIT{uuid4().hex[:5].upper()}"
    async with session_factory() as session:
        seeded = await _seed(session, org_a, ticker)
        await set_org_context(session, org_a.id)
        rows = await EvidenceRepository().list_for_ticker(session, org_a.id, ticker)

    assert {row.source_ref for row in rows} == set(seeded)


# --- service wiring -------------------------------------------------------------


def _service_for(config: dict) -> tuple[AnalysisService, AnalysisRun]:
    service = AnalysisService()
    run = AnalysisRun(
        id=uuid4(),
        org_id=uuid4(),
        ticker_symbol="AAPL",
        status="pending",
        mode="live",
        prompt_version="v1",
        config=config,
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    service._run_repo.update_status = AsyncMock(return_value=run)
    service._evidence_repo.list_for_ticker = AsyncMock(return_value=[])
    service._memory_service.retrieve_relevant_lessons = AsyncMock(return_value=[])
    service._get_redis = lambda: None
    service._stream_graph = AsyncMock(side_effect=RuntimeError("stop after evidence"))
    return service, run


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"trade_date": "2025-06-30"}, AS_OF),
        ({"trade_date": date.today().isoformat()}, None),
        ({}, None),
    ],
)
async def test_execute_run_passes_trade_date_cutoff(config: dict, expected: Any) -> None:
    service, run = _service_for(config)
    with (
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=MagicMock()),
        ),
        pytest.raises(RuntimeError, match="stop after evidence"),
    ):
        await service.execute_run(AsyncMock(), run.org_id, run.id)

    call = service._evidence_repo.list_for_ticker.await_args
    assert call.kwargs["as_of"] == expected
