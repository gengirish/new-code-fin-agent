"""Unit tests for LLM gateway structured-output recovery."""

from __future__ import annotations

import pytest

from quorum.agents.llm_gateway import (
    _parse_failed_generation,
    _recover_oversized_claims,
    _schema_max_claims,
)
from quorum.agents.schemas import RiskCommitteeOutput

pytestmark = pytest.mark.unit

_SAMPLE_ERROR = (
    "Error code: 400 - {'error': {'message': 'tool call validation failed: "
    "parameters for tool RiskCommitteeOutput did not match schema: errors: "
    "[`/claims`: maximum 3 items required, but found 4 items]', "
    "'type': 'invalid_request_error', 'code': 'tool_use_failed', "
    "'failed_generation': '<function=RiskCommitteeOutput>{\"stance\": \"aggressive\", "
    "\"assessment\": \"Strong fundamentals.\", \"claims\": ["
    "{\"text\": \"c1\", \"stance\": \"bullish\", \"confidence\": 0.8, \"evidence_ids\": [\"e1\"]}, "
    "{\"text\": \"c2\", \"stance\": \"bullish\", \"confidence\": 0.7, \"evidence_ids\": [\"e2\"]}, "
    "{\"text\": \"c3\", \"stance\": \"neutral\", \"confidence\": 0.5, \"evidence_ids\": [\"e3\"]}, "
    "{\"text\": \"c4\", \"stance\": \"bullish\", \"confidence\": 0.9, \"evidence_ids\": [\"e4\"]}, "
    "{\"text\": \"c5\", \"stance\": \"bullish\", \"confidence\": 0.8, \"evidence_ids\": [\"e5\"]}"
    "]}</function>'}}"
)


def test_schema_max_claims_risk_committee() -> None:
    assert _schema_max_claims(RiskCommitteeOutput) == 4


def test_parse_failed_generation_from_tool_error() -> None:
    data = _parse_failed_generation(_SAMPLE_ERROR)
    assert data is not None
    assert data["stance"] == "aggressive"
    assert len(data["claims"]) == 5


def test_recover_oversized_claims_truncates_to_schema_max() -> None:
    recovered = _recover_oversized_claims(RiskCommitteeOutput, ValueError(_SAMPLE_ERROR))
    assert recovered is not None
    assert recovered.stance.value == "aggressive"
    assert recovered.assessment == "Strong fundamentals."
    assert len(recovered.claims) == 4
    assert recovered.claims[-1].text == "c4"
