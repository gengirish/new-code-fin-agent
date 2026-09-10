"""Unit tests for the declarative model capability table."""

from __future__ import annotations

import dataclasses

import pytest
from quorum.agents.llm_tiers import TIER_ROUTES
from quorum.agents.model_capabilities import (
    _DEFAULT,
    ModelCapabilities,
    get_capabilities,
)

pytestmark = pytest.mark.unit


class TestResolutionOrder:
    def test_exact_id_beats_pattern(self) -> None:
        """claude-haiku-4-5 must not be caught by any no-sampling pattern."""
        assert get_capabilities("claude-haiku-4-5").accepts_temperature is True

    def test_pattern_beats_default(self) -> None:
        """A family member with no exact entry still loses the sampling params."""
        caps = get_capabilities("claude-sonnet-4-6")
        assert caps is not _DEFAULT
        assert caps.accepts_temperature is False

    def test_dated_snapshot_inherits_family(self) -> None:
        """Forward compat: a new snapshot id resolves like its family, no edit needed."""
        assert get_capabilities("claude-sonnet-4-6-20260101") == get_capabilities(
            "claude-sonnet-4-6"
        )
        assert get_capabilities("claude-opus-4-6-20991231").accepts_temperature is False

    def test_unknown_model_gets_permissive_default(self) -> None:
        caps = get_capabilities("totally-made-up-model-id")
        assert caps == _DEFAULT
        assert caps.accepts_temperature is True
        assert caps.supports_tools is True
        assert caps.preferred_structured_method == "function_calling"

    def test_namespaced_id_resolves_to_underlying_model(self) -> None:
        """An OpenRouter/Bedrock-style prefix must not hide the model's quirks."""
        assert get_capabilities("anthropic/claude-sonnet-5").accepts_temperature is False
        assert get_capabilities("us.anthropic.claude-sonnet-4-6-v1").accepts_temperature is False
        assert get_capabilities("anthropic/claude-haiku-4-5").accepts_temperature is True

    def test_unknown_namespace_is_not_stripped(self) -> None:
        """A third-party finetune has unknown quirks — it keeps the default."""
        assert get_capabilities("somevendor/claude-sonnet-5") == _DEFAULT

    def test_lookup_is_case_and_whitespace_insensitive(self) -> None:
        assert get_capabilities("  Claude-Sonnet-5 ").accepts_temperature is False

    def test_nim_slashed_model_id_is_looked_up_whole(self) -> None:
        """NIM ids embed a vendor segment; it is part of the name, not a namespace."""
        assert get_capabilities("openai/gpt-oss-20b") == _DEFAULT


class TestSamplingRegression:
    """Regression: the exact ids that 400 on `temperature` must still omit it."""

    # Verbatim from the removed `_NO_SAMPLING_MODEL_PREFIXES` in llm_gateway.py.
    NO_SAMPLING = (
        "claude-opus-4-6",
        "claude-opus-4-7",
        "claude-opus-4-8",
        "claude-opus-5",
        "claude-sonnet-4-6",
        "claude-sonnet-5",
        "claude-fable-5",
        "claude-mythos-5",
    )

    @pytest.mark.parametrize("model", NO_SAMPLING)
    def test_no_sampling_families_reject_all_sampling_params(self, model: str) -> None:
        caps = get_capabilities(model)
        assert caps.accepts_temperature is False
        assert caps.accepts_top_p is False
        assert caps.accepts_top_k is False

    @pytest.mark.parametrize("model", NO_SAMPLING)
    def test_no_sampling_families_still_do_tool_calling(self, model: str) -> None:
        """Structured claims ride the tools API — that must stay available."""
        assert get_capabilities(model).supports_tools is True

    @pytest.mark.parametrize(
        "model",
        ["claude-haiku-4-5", "claude-3-5-haiku-latest", "claude-3-5-sonnet-latest"],
    )
    def test_pre_4_6_claude_still_accepts_temperature(self, model: str) -> None:
        assert get_capabilities(model).accepts_temperature is True


class TestTableShape:
    def test_capabilities_are_frozen(self) -> None:
        caps = get_capabilities("claude-sonnet-5")
        with pytest.raises(dataclasses.FrozenInstanceError):
            caps.accepts_temperature = True  # type: ignore[misc]

    def test_default_is_fully_permissive(self) -> None:
        """Nothing regresses for a model we have never heard of."""
        for field in dataclasses.fields(ModelCapabilities):
            if field.name == "preferred_structured_method":
                continue
            assert getattr(_DEFAULT, field.name) is True, field.name

    def test_every_live_route_resolves(self) -> None:
        """Every model in the live routing table has a defined resolution."""
        for routes in TIER_ROUTES.values():
            for _provider, model in routes:
                assert isinstance(get_capabilities(model), ModelCapabilities)
