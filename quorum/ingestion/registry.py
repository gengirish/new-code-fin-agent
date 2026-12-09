"""Which credentialed sources are available on this deployment."""

from __future__ import annotations

from quorum.config import Settings, get_settings
from quorum.ingestion.credentialed import CredentialedSource
from quorum.ingestion.mock_vendor import MockVendorSource


def credentialed_sources(settings: Settings | None = None) -> list[CredentialedSource]:
    """Credentialed sources to register. The mock vendor is explicit opt-in, never in prod."""
    settings = settings or get_settings()
    sources: list[CredentialedSource] = []
    if settings.enable_mock_vendor and settings.app_env != "production":
        sources.append(MockVendorSource())
    return sources
