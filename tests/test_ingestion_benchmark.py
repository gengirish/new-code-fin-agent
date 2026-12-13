"""Price ingest stores the ticker's own benchmark index (D1 investigation)."""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.parametrize(("ticker", "benchmark"), [("TATASTEEL.NS", "^NSEI"), ("MSFT", "SPY")])
async def test_stub_price_ingest_uses_exchange_benchmark(
    session_factory: Any,
    org_a: Any,
    ingestion_stub_env: None,
    ticker: str,
    benchmark: str,
) -> None:
    from quorum.infra.db import set_org_context
    from quorum.repositories.market_data import MarketDataRepository
    from quorum.repositories.ticker import TickerRepository
    from quorum.services.ingestion_service import IngestionService

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = await TickerRepository().upsert(session, org_id=org_a.id, symbol=ticker)
        await IngestionService()._persist_price_history(
            session, org_id=org_a.id, ticker_id=row.id, ticker_symbol=ticker
        )
        market = MarketDataRepository()
        assert await market.has_price_data(session, org_a.id, benchmark)
        if benchmark != "SPY":
            assert not await market.has_price_data(session, org_a.id, "SPY")
        await session.rollback()
