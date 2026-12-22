"""Unit tests for cost-tier LLM routing."""

from __future__ import annotations

import pytest
from quorum.agents.llm_tiers import (
    TIER_ROUTES,
    ResolvedModel,
    anthropic_api_keys,
    provider_available,
    resolve_tier,
    tier_for_node,
    tier_route_candidates,
)

pytestmark = pytest.mark.unit


def test_tier_for_node_analysts_are_fast() -> None:
    assert tier_for_node("fundamentals_analyst") == "fast"
    assert tier_for_node("technical_analyst") == "fast"


def test_tier_for_node_pm_is_premium() -> None:
    assert tier_for_node("portfolio_manager") == "premium"


def test_resolve_fast_tier_prefers_haiku_even_with_nim_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NIM is out of the routes until a model passes a real chat request (2026-12-10)."""
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    resolved = resolve_tier("fast")
    assert resolved.provider == "anthropic"
    assert resolved.model == "claude-haiku-4-5"


def test_legacy_nim_provider_needs_an_explicit_model(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY_BACKUP", "LLM_DEFAULT_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setenv("LLM_PROVIDER", "nim")
    assert resolve_tier("fast").provider == "stub"
    monkeypatch.setenv("LLM_DEFAULT_MODEL", "vendor/some-model")
    assert resolve_tier("fast") == ResolvedModel("nim", "vendor/some-model", "fast")


def test_no_tier_routes_a_retired_model() -> None:
    """Every model that returned 404/410 (2026-09-08, 2026-12-10) must stay out of the routes."""
    retired = {
        "openai/gpt-oss-20b",
        "meta/llama-3.1-8b-instruct",
        "meta/llama-3.3-70b-instruct",
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gpt-4o-mini",
        "claude-3-5-haiku-latest",
        "claude-3-5-sonnet-latest",
    }
    routed = {model for routes in TIER_ROUTES.values() for _, model in routes}
    assert routed & retired == set()


def test_every_tier_has_a_fallback_route() -> None:
    """A single route means one retirement takes the tier down — as happened on 09-07."""
    for tier, routes in TIER_ROUTES.items():
        assert len(routes) >= 2, f"tier {tier} has no fallback"


def test_tier_route_candidates_filters_missing_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("NIM_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert tier_route_candidates("fast") == [
        ("anthropic", "claude-haiku-4-5"),
        ("anthropic", "claude-sonnet-5"),
    ]


def test_resolve_standard_tier_prefers_anthropic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    resolved = resolve_tier("standard")
    assert resolved.provider == "anthropic"
    assert resolved.model == "claude-haiku-4-5"


def test_resolve_premium_tier_prefers_sonnet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "google-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    resolved = resolve_tier("premium")
    assert resolved.provider == "anthropic"
    assert resolved.model == "claude-sonnet-5"


def test_resolve_tier_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_TIER_FAST_PROVIDER", "openai")
    monkeypatch.setenv("LLM_TIER_FAST_MODEL", "gpt-4o-mini")
    resolved = resolve_tier("fast")
    assert resolved.provider == "openai"
    assert resolved.model == "gpt-4o-mini"


def test_anthropic_api_keys_dedupes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "primary")
    monkeypatch.setenv("ANTHROPIC_API_KEY_BACKUP", "backup")
    assert anthropic_api_keys() == ["primary", "backup"]
    assert provider_available("anthropic") is True
