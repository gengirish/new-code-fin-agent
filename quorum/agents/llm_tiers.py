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

# NVIDIA NIM retires model endpoints on a published EOL date (410 Gone afterwards).
# Keep this pointing at a currently-served model; NIM is last in every tier route
# because its catalog churns faster than the other providers'.
NIM_DEFAULT_MODEL = "meta/llama-3.3-70b-instruct"

# USD per 1M tokens (input, output) — used for run cost metering.
MODEL_COSTS: dict[str, tuple[float, float]] = {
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
TIER_ROUTES: dict[LLMTier, list[tuple[str, str]]] = {
    "fast": [
        ("groq", "llama-3.1-8b-instant"),
        ("google", "gemini-2.0-flash-lite"),
        ("openai", "gpt-4o-mini"),
        ("nim", NIM_DEFAULT_MODEL),
    ],
    "standard": [
        ("groq", "llama-3.3-70b-versatile"),
        ("google", "gemini-2.0-flash"),
        ("anthropic", "claude-3-5-haiku-latest"),
        ("openai", "gpt-4o-mini"),
        ("nim", NIM_DEFAULT_MODEL),
    ],
    "premium": [
        ("google", "gemini-2.0-flash"),
        ("anthropic", "claude-3-5-haiku-latest"),
        ("openai", "gpt-4o-mini"),
        ("groq", "llama-3.3-70b-versatile"),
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
            "nim": NIM_DEFAULT_MODEL,
            "openai": "gpt-4o-mini",
            "anthropic": "claude-3-5-haiku-latest",
        }
        model = legacy_model or default_models.get(legacy_provider, "gpt-4o-mini")
        return ResolvedModel(legacy_provider, model, tier)

    return ResolvedModel("stub", "quorum-stub", tier)


def tier_route_candidates(tier: LLMTier) -> list[tuple[str, str]]:
    """Available (provider, model) routes for a tier, in preference order."""
    return [(p, m) for p, m in TIER_ROUTES[tier] if provider_available(p)]
