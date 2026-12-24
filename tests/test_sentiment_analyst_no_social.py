"""The sentiment analyst never borrows non-social evidence to make sentiment claims."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import patch

import pytest
from quorum.agents.nodes.analysts import news_analyst_node, sentiment_analyst_node
from quorum.agents.state import AgentState

pytestmark = pytest.mark.unit


def _evidence(eid: str, source_type: str, content: str) -> dict[str, Any]:
    return {
        "id": eid,
        "source_type": source_type,
        "source_ref": f"{source_type}:x",
        "content": content,
    }


def _state(*evidence: dict[str, Any]) -> AgentState:
    return cast(
        AgentState,
        {
            "ticker": "AAPL",
            "trade_date": "2026-12-24",
            "lessons_context": [],
            "evidence": list(evidence),
        },
    )


def _stub_gateway(mock: Any, summary: str) -> Any:
    gateway = mock.return_value
    gateway.is_stub = True
    gateway.usage.cost_usd = 0.0
    gateway.structured.return_value = type("Out", (), {"summary": summary, "claims": []})()
    return gateway


def test_no_social_evidence_is_not_assessed_without_an_llm_call() -> None:
    """Run 8c5089b7: sentiment claims were written from an SEC debt filing."""
    state = _state(_evidence("ev-sec", "sec_edgar", "Apple issued $2.25B of notes"))

    with patch("quorum.agents.nodes.analysts.gateway_for_node") as gateway_for_node:
        result = sentiment_analyst_node(state)

    gateway_for_node.assert_not_called()
    assert result["claims"] == []
    assert result["sentiment_summary"].startswith("Not assessed: no social evidence")
    assert "AAPL" in result["sentiment_summary"]
    assert "llm_routes" not in result


def test_social_evidence_still_goes_to_the_llm() -> None:
    state = _state(
        _evidence("ev-sec", "sec_edgar", "Apple issued notes"),
        _evidence("ev-soc", "social", "StockTwits: bullish on $AAPL"),
    )

    with patch("quorum.agents.nodes.analysts.gateway_for_node") as gateway_for_node:
        gateway = _stub_gateway(gateway_for_node, "Chatter leans bullish")
        result = sentiment_analyst_node(state)

    gateway.structured.assert_called_once()
    assert gateway.structured.call_args.kwargs["context"]["evidence_ids"] == ["ev-soc"]
    assert result["sentiment_summary"] == "Chatter leans bullish"


def test_other_analysts_keep_their_fallback() -> None:
    """Only sentiment is restricted; news still runs on what was ingested."""
    state = _state(_evidence("ev-sec", "sec_edgar", "Apple issued notes"))

    with patch("quorum.agents.nodes.analysts.gateway_for_node") as gateway_for_node:
        gateway = _stub_gateway(gateway_for_node, "News view")
        result = news_analyst_node(state)

    gateway.structured.assert_called_once()
    assert result["news_summary"] == "News view"
