"""Cost-tier LLM routing — cheap models for bulk work, premium for final synthesis."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

LLMTier = Literal["fast", "standard", "premium"]

_PROVIDER_KEYS: dict[str, tuple[str, ...]] = {
    "groq": ("GROQ_API_KEY",),
    "google": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "gemini": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "nim": ("NIM_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY_BACKUP"),
}

# USD per 1M tokens (input, output) — used for run cost metering.
MODEL_COSTS: dict[str, tuple[float, float]] = {
    # Anthropic first-party API rates.
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5": (5.00, 25.00),
    # Retired models, kept so historical runs still price correctly.
    # NVIDIA's build endpoint is credit-metered, not billed per token: recorded as
    # zero rather than a fabricated rate. Report NIM-served runs as "cost not
    # metered", never as free.
    "openai/gpt-oss-20b": (0.0, 0.0),
    "meta/llama-3.3-70b-instruct": (0.20, 0.20),
    "llama-3.1-8b-instant": (0.05, 0.08),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.0-flash-lite": (0.075, 0.30),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "default": (0.50, 1.50),
}

# Node → tier mapping (cost optimization):
#   fast     — 4 analyst nodes (high volume structured output)
#   standard — debate + trader (reasoning, moderate volume)
#   premium  — portfolio manager (single high-stakes synthesis)
TIER_NODE_DEFAULTS: dict[str, LLMTier] = {
    "fundamentals_analyst": "fast",
    "sentiment_analyst": "fast",
    "news_analyst": "fast",
    "technical_analyst": "fast",
    "bull_researcher": "standard",
    "bear_researcher": "standard",
    "risk_aggressive": "standard",
    "risk_conservative": "standard",
    "risk_neutral": "standard",
    "trader": "standard",
    "portfolio_manager": "premium",
}

# Preferred provider + model per tier, then cheaper fallbacks when a key is missing.
#
# Repointed 2026-09-08: every model previously listed here had been retired by its
# provider and returned 404/410, so a run fell through every route in every tier and
# failed outright. Only routes verified against the live provider APIs on that date
# are listed. The retired Groq (llama-3.1-8b-instant, llama-3.3-70b-versatile),
# Google (gemini-2.0-flash, gemini-2.0-flash-lite) and OpenAI (gpt-4o-mini) routes
# were removed rather than guessed at — re-add them with a model id confirmed
# against `GET /v1/models` for that provider, never from memory. Their MODEL_COSTS
# entries are retained above so historical runs still price correctly.
#
# 2026-12-10: NIM `openai/gpt-oss-20b` reached end of life on 2026-11-18 (410 Gone),
# so every fast-tier call paid a failed round trip before falling back to Haiku. No
# NIM replacement could be verified: the NIM key lists models but every chat request
# returns 403. NIM is out of the routes until a model id passes a real chat request.
# The second route in fast/standard only serves if Haiku itself is retired.
TIER_ROUTES: dict[LLMTier, list[tuple[str, str]]] = {
    "fast": [
        ("anthropic", "claude-haiku-4-5"),
        ("anthropic", "claude-sonnet-5"),
    ],
    "standard": [
        ("anthropic", "claude-haiku-4-5"),
        ("anthropic", "claude-sonnet-5"),
    ],
    "premium": [
        ("anthropic", "claude-sonnet-5"),
        ("anthropic", "claude-haiku-4-5"),
    ],
}


@dataclass(frozen=True)
class ResolvedModel:
    provider: str
    model: str
    tier: LLMTier


def anthropic_api_keys() -> list[str]:
    """Primary + backup Anthropic keys for rate-limit failover."""
    keys: list[str] = []
    for env_name in ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY_BACKUP"):
        value = (os.environ.get(env_name) or "").strip()
        if value and value not in keys:
            keys.append(value)
    return keys


def provider_available(provider: str) -> bool:
    if provider.strip().lower() == "anthropic":
        return bool(anthropic_api_keys())
    keys = _PROVIDER_KEYS.get(provider.strip().lower(), ())
    return any((os.environ.get(key) or "").strip() for key in keys)


def tier_for_node(node: str) -> LLMTier:
    return TIER_NODE_DEFAULTS.get(node, "standard")


def resolve_tier(tier: LLMTier) -> ResolvedModel:
    """Pick provider/model for a cost tier with env overrides and key-based fallback."""
    prefix = f"LLM_TIER_{tier.upper()}"
    override_provider = (os.environ.get(f"{prefix}_PROVIDER") or "").strip().lower()
    override_model = (os.environ.get(f"{prefix}_MODEL") or "").strip()

    if override_provider and override_model and provider_available(override_provider):
        return ResolvedModel(override_provider, override_model, tier)

    for provider, model in TIER_ROUTES[tier]:
        if provider_available(provider):
            return ResolvedModel(provider, model, tier)

    # Legacy single-provider env (LLM_PROVIDER + LLM_DEFAULT_MODEL)
    legacy_provider = (os.environ.get("LLM_PROVIDER") or "groq").strip().lower()
    legacy_model = (os.environ.get("LLM_DEFAULT_MODEL") or "").strip()
    if provider_available(legacy_provider):
        default_models = {
            "groq": "llama-3.3-70b-versatile",
            "google": "gemini-2.0-flash",
            "gemini": "gemini-2.0-flash",
            "openai": "gpt-4o-mini",
            "anthropic": "claude-3-5-haiku-latest",
        }
        # NIM has no default: its catalog churns, so it needs LLM_DEFAULT_MODEL.
        model = legacy_model or default_models.get(legacy_provider, "gpt-4o-mini")
        if legacy_provider != "nim" or legacy_model:
            return ResolvedModel(legacy_provider, model, tier)

    return ResolvedModel("stub", "quorum-stub", tier)


def tier_route_candidates(tier: LLMTier) -> list[tuple[str, str]]:
    """Available (provider, model) routes for a tier, in preference order."""
    return [(p, m) for p, m in TIER_ROUTES[tier] if provider_available(p)]
