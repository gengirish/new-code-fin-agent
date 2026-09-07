"""Unit tests for cost-tier LLM routing."""

from __future__ import annotations

import pytest
from quorum.agents.llm_tiers import (
    TIER_ROUTES,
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


def test_resolve_fast_tier_prefers_groq_over_nim(monkeypatch: pytest.MonkeyPatch) -> None:
    """NIM retired llama-3.1-8b (410 Gone); its catalog churns, so it ranks last."""
    monkeypatch.setenv("NIM_API_KEY", "nvapi-test")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    resolved = resolve_tier("fast")
    assert resolved.provider == "groq"
    assert resolved.model == "llama-3.1-8b-instant"


def test_no_tier_routes_a_retired_model() -> None:
    routed = {model for routes in TIER_ROUTES.values() for _, model in routes}
    assert "meta/llama-3.1-8b-instruct" not in routed


def test_tier_route_candidates_filters_missing_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("NIM_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    assert tier_route_candidates("fast") == [("groq", "llama-3.1-8b-instant")]


def test_resolve_standard_tier_prefers_groq(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    resolved = resolve_tier("standard")
    assert resolved.provider == "groq"
    assert resolved.model == "llama-3.3-70b-versatile"


def test_resolve_premium_tier_prefers_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "google-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    resolved = resolve_tier("premium")
    assert resolved.provider == "google"
    assert resolved.model == "gemini-2.0-flash"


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
