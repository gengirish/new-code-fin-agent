"""Unit tests for market_data repository horizon helpers."""

from __future__ import annotations

from datetime import date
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
