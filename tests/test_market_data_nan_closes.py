"""D1: non-finite closes already stored in price_series must not reach returns."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

pytestmark = pytest.mark.integration

NAN = float("nan")


@pytest.mark.asyncio
async def test_horizon_return_skips_stored_nan_close(session_factory: Any, org_a: Any) -> None:
    from quorum.domain.models import PriceSeries, Ticker
    from quorum.infra.db import set_org_context
    from quorum.repositories.market_data import MarketDataRepository

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        spy = Ticker(org_id=org_a.id, symbol="SPY")
        session.add(spy)
        await session.flush()
        bars = {
            date(2026, 11, 2): 500.0,
            date(2026, 11, 6): 510.0,  # last real close inside the 1w window
            date(2026, 11, 9): NAN,  # the window end lands on a NaN bar
        }
        session.add_all(
            PriceSeries(org_id=org_a.id, ticker_id=spy.id, date=d, close=c) for d, c in bars.items()
        )
        await session.flush()

        repo = MarketDataRepository()
        realized, _start, end = await repo.compute_horizon_return(
            session, org_a.id, "SPY", date(2026, 11, 2), "1w"
        )
        assert end == date(2026, 11, 9)
        assert realized == pytest.approx(0.02)

        await session.rollback()


@pytest.mark.asyncio
async def test_only_nan_closes_count_as_no_price_data(session_factory: Any, org_a: Any) -> None:
    from quorum.domain.models import PriceSeries, Ticker
    from quorum.infra.db import set_org_context
    from quorum.repositories.market_data import MarketDataRepository

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        idx = Ticker(org_id=org_a.id, symbol="^NSEI")
        session.add(idx)
        await session.flush()
        session.add(
            PriceSeries(org_id=org_a.id, ticker_id=idx.id, date=date(2026, 11, 2), close=NAN)
        )
        await session.flush()

        repo = MarketDataRepository()
        assert await repo.has_price_data(session, org_a.id, "^NSEI") is False
        realized, *_ = await repo.compute_horizon_return(
            session, org_a.id, "^NSEI", date(2026, 11, 2), "1w"
        )
        assert realized is None

        await session.rollback()
