"""Unit tests for market_data repository horizon helpers."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from quorum.repositories.market_data import OUTCOME_HORIZON_DAYS, MarketDataRepository

pytestmark = pytest.mark.unit


class TestOutcomeHorizons:
    def test_supported_horizons(self) -> None:
        assert set(OUTCOME_HORIZON_DAYS) == {"1w", "1m", "3m"}
        assert OUTCOME_HORIZON_DAYS["1w"] == 7
        assert OUTCOME_HORIZON_DAYS["1m"] == 30
        assert OUTCOME_HORIZON_DAYS["3m"] == 90


@pytest.mark.asyncio
async def test_bulk_insert_social_uses_executemany_not_orm_values() -> None:
    repo = MarketDataRepository()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=SimpleNamespace(rowcount=1))
    session.flush = AsyncMock()
    org_id = "00000000-0000-0000-0000-000000000001"
    rows = [
        {
            "org_id": org_id,
            "ticker_symbol": "MSFT",
            "platform": "stocktwits",
            "post_id": "abc",
            "content": "hello",
            "posted_at": None,
            "metadata": {},
        }
    ]

    count = await repo.bulk_insert_social(session, rows)

    assert count == 1
    session.execute.assert_awaited_once()
    stmt, params = session.execute.await_args.args
    assert params == [repo._social_values(rows[0])]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "social_posts" in compiled
    assert "ON CONFLICT" in compiled.upper()


@pytest.mark.asyncio
async def test_compute_horizon_return_delegates_to_compute_return() -> None:
    repo = MarketDataRepository()
    session = AsyncMock()
    org_id = "org-id"
    decided = date(2024, 6, 1)

    with patch.object(
        repo,
        "compute_return",
        new=AsyncMock(return_value=0.08),
    ) as mock_compute:
        result, start, end = await repo.compute_horizon_return(
            session, org_id, "AAPL", decided, "1m"
        )

    mock_compute.assert_awaited_once_with(session, org_id, "AAPL", decided, date(2024, 7, 1))
    assert result == 0.08
    assert start == decided
    assert end == date(2024, 7, 1)


@pytest.mark.asyncio
async def test_compute_horizon_return_rejects_unknown_horizon() -> None:
    repo = MarketDataRepository()
    with pytest.raises(ValueError, match="Unsupported outcome horizon"):
        await repo.compute_horizon_return(AsyncMock(), "org", "AAPL", date.today(), "6m")


class TestCoerceDatetime:
    def test_parses_isoformat(self) -> None:
        result = MarketDataRepository._coerce_datetime("2026-07-07T10:49:34+00:00")
        assert result == datetime(2026, 7, 7, 10, 49, 34, tzinfo=result.tzinfo)

    def test_parses_rfc2822_news_date(self) -> None:
        result = MarketDataRepository._coerce_datetime("Tue, 07 Jul 2026 10:49:34 +0000")
        assert result is not None
        assert result.year == 2026
        assert result.month == 7
        assert result.day == 7
        assert result.hour == 10
        assert result.minute == 49
        assert result.second == 34
