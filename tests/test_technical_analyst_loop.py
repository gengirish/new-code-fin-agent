"""Regression tests for asyncio.run poisoning the worker event loop."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from quorum.agents.nodes.analysts import technical_analyst_node
from quorum.ingestion.adapter import get_technical_data_sync

pytestmark = pytest.mark.unit


def test_get_technical_data_sync_rejects_running_loop() -> None:
    async def _check() -> None:
        with pytest.raises(RuntimeError, match="active event loop"):
            get_technical_data_sync("AAPL", "2026-07-10")

    asyncio.run(_check())


@pytest.mark.asyncio
async def test_technical_analyst_node_uses_async_adapter() -> None:
    state = {
        "ticker": "AAPL",
        "trade_date": "2026-07-10",
        "lessons_context": [],
        "evidence": [
            {
                "id": "ev-1",
                "source_type": "yahoo_finance",
                "source_ref": "yahoo:quote:AAPL",
                "content": "AAPL last price 190 USD",
            }
        ],
    }
    technical_payload = {
        "ticker": "AAPL",
        "date": "2026-07-10",
        "ohlcv": [{"Date": "2026-07-10", "Close": 190.0}],
        "indicators": {"rsi_14": 55.0},
    }

    with (
        patch(
            "quorum.agents.nodes.analysts.get_technical_data",
            new=AsyncMock(return_value=technical_payload),
        ) as fetch_mock,
        # The node resolves its gateway through `gateway_for_node`, not by
        # constructing `LLMGateway` — patching the latter silently no-ops.
        patch("quorum.agents.nodes.analysts.gateway_for_node") as gateway_for_node_mock,
    ):
        gateway = gateway_for_node_mock.return_value
        gateway.is_stub = True
        gateway.usage.cost_usd = 0.0
        gateway.structured.return_value = type(
            "Out",
            (),
            {
                "summary": "Technical view",
                "claims": [],
            },
        )()

        result = await technical_analyst_node(state)

    fetch_mock.assert_awaited_once_with("AAPL", "2026-07-10")
    assert result["technical_summary"] == "Technical view"
