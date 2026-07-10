"""Production configuration validation tests."""

from __future__ import annotations

import pytest

from quorum.config import Settings
from quorum.infra.production import validate_production_settings


@pytest.mark.unit
def test_production_validation_skips_in_development() -> None:
    settings = Settings(app_env="development", clerk_secret_key=None)
    validate_production_settings(settings)


@pytest.mark.unit
def test_production_validation_requires_clerk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    settings = Settings(
        app_env="production",
        clerk_secret_key=None,
        cors_origins="https://app.example.com",
    )
    with pytest.raises(RuntimeError, match="Clerk auth"):
        validate_production_settings(settings)


@pytest.mark.unit
def test_production_validation_worker_skips_clerk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    settings = Settings(
        app_env="production",
        clerk_secret_key=None,
        cors_origins="",
    )
    validate_production_settings(settings, role="worker")
