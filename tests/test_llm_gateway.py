"""Unit tests for LLM gateway structured-output recovery."""

from __future__ import annotations

import dataclasses
import sys
import types

import pytest
from quorum.agents.llm_gateway import (
    LLMGateway,
    _build_chat_model,
    _is_model_unavailable_error,
    _is_truncated_output_error,
    _parse_failed_generation,
    _recover_oversized_claims,
    _schema_max_claims,
)
from quorum.agents.model_capabilities import get_capabilities
from quorum.agents.schemas import RiskCommitteeOutput

pytestmark = pytest.mark.unit

_SAMPLE_ERROR = (
    "Error code: 400 - {'error': {'message': 'tool call validation failed: "
    "parameters for tool RiskCommitteeOutput did not match schema: errors: "
    "[`/claims`: maximum 3 items required, but found 4 items]', "
    "'type': 'invalid_request_error', 'code': 'tool_use_failed', "
    '\'failed_generation\': \'<function=RiskCommitteeOutput>{"stance": "aggressive", '
    '"assessment": "Strong fundamentals.", "claims": ['
    '{"text": "c1", "stance": "bullish", "confidence": 0.8, "evidence_ids": ["e1"]}, '
    '{"text": "c2", "stance": "bullish", "confidence": 0.7, "evidence_ids": ["e2"]}, '
    '{"text": "c3", "stance": "neutral", "confidence": 0.5, "evidence_ids": ["e3"]}, '
    '{"text": "c4", "stance": "bullish", "confidence": 0.9, "evidence_ids": ["e4"]}, '
    '{"text": "c5", "stance": "bullish", "confidence": 0.8, "evidence_ids": ["e5"]}'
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


_EOL_ERROR = (
    "Error code: 410 - {'type': 'about:blank', 'title': 'Gone', 'status': 410, "
    "'detail': \"The model 'meta/llama-3.1-8b-instruct' has reached its end of life "
    'on 2026-08-26T09:00:00Z and is no longer available."}'
)


def test_model_eol_410_is_treated_as_unavailable() -> None:
    assert _is_model_unavailable_error(RuntimeError(_EOL_ERROR)) is True


def test_rate_limit_is_not_treated_as_model_unavailable() -> None:
    assert _is_model_unavailable_error(RuntimeError("Error code: 429 rate limit")) is False


def test_gateway_fails_over_to_next_route_on_eol(monkeypatch: pytest.MonkeyPatch) -> None:
    """A retired model must not abort the run — the next tier route serves it."""
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    built: list[tuple[str, str]] = []

    def fake_build(provider: str, model: str, temperature: float, **_: object) -> object:
        built.append((provider, model))
        return object()

    monkeypatch.setattr("quorum.agents.llm_gateway._build_chat_model", fake_build)

    gateway = LLMGateway(tier="fast", stub=False)
    assert gateway.provider == "nim"

    calls: list[object] = []

    def invoke(chat: object) -> str:
        calls.append(chat)
        if len(calls) == 1:
            raise RuntimeError(_EOL_ERROR)
        return "ok"

    assert gateway._invoke_with_failover(invoke) == "ok"
    assert built[-1] == ("anthropic", "claude-haiku-4-5")
    # The working route is pinned so later nodes skip the dead model.
    assert (gateway.provider, gateway.model) == ("anthropic", "claude-haiku-4-5")


def test_gateway_reraises_when_all_routes_are_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setattr(
        "quorum.agents.llm_gateway._build_chat_model",
        lambda *a, **k: object(),
    )
    gateway = LLMGateway(tier="fast", stub=False)

    def always_gone(_chat: object) -> str:
        raise RuntimeError(_EOL_ERROR)

    with pytest.raises(RuntimeError, match="410"):
        gateway._invoke_with_failover(always_gone)


_TRUNCATED_ERROR = (
    "1 validation error for AnalystNodeOutput  Invalid JSON: EOF while parsing a "
    'string at line 1 column 582 [type=json_invalid, input_value=\'{"summary":"Based '
    'on the..."evidence_ids":[  "]}]}\', input_type=str]'
)


def test_truncated_json_is_detected() -> None:
    assert _is_truncated_output_error(RuntimeError(_TRUNCATED_ERROR)) is True


def test_truncated_json_is_not_a_model_unavailable_error() -> None:
    assert _is_model_unavailable_error(RuntimeError(_TRUNCATED_ERROR)) is False


def _fast_tier_gateway(monkeypatch: pytest.MonkeyPatch) -> LLMGateway:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(
        "quorum.agents.llm_gateway._build_chat_model",
        lambda *a, **k: object(),
    )
    return LLMGateway(tier="fast", stub=False)


def test_truncated_output_retries_same_model_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cut-off JSON is transient — one retry on the same route should recover it."""
    gateway = _fast_tier_gateway(monkeypatch)
    before = (gateway.provider, gateway.model)
    calls = {"n": 0}

    def invoke(_chat: object) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError(_TRUNCATED_ERROR)
        return "ok"

    assert gateway._invoke_with_failover(invoke) == "ok"
    assert calls["n"] == 2
    # A transient truncation must not move the gateway off its route.
    assert (gateway.provider, gateway.model) == before


def test_repeated_truncation_falls_over_to_next_route(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = _fast_tier_gateway(monkeypatch)
    calls = {"n": 0}

    def invoke(_chat: object) -> str:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise RuntimeError(_TRUNCATED_ERROR)
        return "ok"

    assert gateway._invoke_with_failover(invoke) == "ok"
    assert gateway.provider == "anthropic"


def test_truncation_on_every_route_reraises(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = _fast_tier_gateway(monkeypatch)

    def always_truncated(_chat: object) -> str:
        raise RuntimeError(_TRUNCATED_ERROR)

    with pytest.raises(RuntimeError, match="EOF while parsing"):
        gateway._invoke_with_failover(always_truncated)


def _anthropic_kwargs(monkeypatch: pytest.MonkeyPatch, model: str) -> dict[str, object]:
    """Build an Anthropic chat model offline and capture the kwargs it was given."""
    captured: dict[str, object] = {}

    class FakeChatAnthropic:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    fake_module = types.ModuleType("langchain_anthropic")
    fake_module.ChatAnthropic = FakeChatAnthropic  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "langchain_anthropic", fake_module)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    built = _build_chat_model("anthropic", model, 0.1)
    assert isinstance(built, FakeChatAnthropic)
    return captured


@pytest.mark.parametrize(
    "model",
    [
        "claude-sonnet-5",
        "claude-opus-5",
        "claude-sonnet-4-6",
        # A dated snapshot must inherit the family quirk without a table edit.
        "claude-sonnet-4-6-20260101",
    ],
)
def test_temperature_omitted_for_claude_models_that_reject_it(
    monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    """Regression: these ids 400 on `temperature`; the gateway must not send it."""
    kwargs = _anthropic_kwargs(monkeypatch, model)
    assert "temperature" not in kwargs
    assert kwargs["model"] == model


def test_temperature_sent_for_claude_models_that_accept_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kwargs = _anthropic_kwargs(monkeypatch, "claude-haiku-4-5")
    assert kwargs["temperature"] == 0.1


def test_gateway_reads_the_capability_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """The quirk lives in model_capabilities, not in a hardcoded set in the gateway."""
    monkeypatch.setattr(
        "quorum.agents.llm_gateway.get_capabilities",
        lambda _model: dataclasses.replace(
            get_capabilities("claude-haiku-4-5"), accepts_temperature=False
        ),
    )
    kwargs = _anthropic_kwargs(monkeypatch, "claude-haiku-4-5")
    assert "temperature" not in kwargs
