"""Production environment validation — fail fast on misconfiguration."""

from __future__ import annotations

import logging
import os

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.config import Settings
from quorum.infra.clerk_keys import clerk_dev_findings, settings_env
from quorum.infra.secrets_crypto import CredentialCryptoError, load_key_ring
from quorum.ingestion.base import ingestion_stub_enabled

logger = logging.getLogger(__name__)


def validate_production_settings(
    settings: Settings,
    *,
    role: str = "api",
) -> None:
    """Raise on critical misconfiguration when APP_ENV=production.

    API validates auth/CORS; worker only needs DB/Redis/LLM (no HTTP surface).
    """
    if settings.app_env != "production":
        return

    errors: list[str] = []

    if os.environ.get("QUORUM_LLM_STUB", "").lower() in ("1", "true", "yes"):
        errors.append("QUORUM_LLM_STUB must not be set in production")

    if ingestion_stub_enabled():
        errors.append("QUORUM_INGESTION_STUB must not be set in production")

    if stub_mode_enabled():
        errors.append("LLM stub mode is active (missing provider API keys or QUORUM_LLM_STUB set)")

    if settings.enable_mock_vendor:
        errors.append("QUORUM_MOCK_VENDOR must not be set in production")

    if settings.data_connection_key:
        # Optional feature: unset means connections fail closed. A set-but-malformed key
        # would only surface on the first connect, so catch it at boot.
        try:
            load_key_ring(settings)
        except CredentialCryptoError:
            errors.append("DATA_CONNECTION_KEY / DATA_CONNECTION_PREVIOUS_KEYS are invalid")

    if role == "api":
        if not settings.clerk_configured:
            errors.append("Clerk auth is not configured (CLERK_SECRET_KEY or JWKS required)")

        if not settings.cors_origin_list:
            errors.append("CORS_ORIGINS must include the Vercel frontend URL")

    if errors:
        detail = "; ".join(errors)
        raise RuntimeError(f"Production configuration invalid: {detail}")

    if role == "api":
        # Warn, never raise: production runs on Clerk development keys today (QA D15),
        # and refusing to start would take the API down. See docs/qa-demo-2026-12-10.
        for finding in clerk_dev_findings(settings_env(settings)):
            logger.warning("Clerk: %s; move to production keys before customer use", finding)

    if not settings.stripe_secret_key:
        logger.warning("Stripe not configured — billing checkout uses labeled stub mode")

    if not all(
        (
            settings.r2_bucket,
            settings.r2_access_key_id,
            settings.r2_secret_access_key,
            settings.r2_endpoint_url,
        )
    ):
        logger.info("R2 not fully configured — reports served via authenticated API download")
