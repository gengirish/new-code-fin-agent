"""Detect Clerk *development-instance* credentials (QA D15).

Clerk development keys carry ``_test_`` (``pk_test_…``, ``sk_test_…``) and their
Frontend API / JWKS lives on ``*.clerk.accounts.dev``. They work, but show the
"Development mode" banner, cap users, and must not back a customer demo.

This module only *reports*. At API startup the result is logged as a warning, never
raised: production currently runs on development keys, and failing startup would take
the API down. ``scripts/preflight_clerk_keys.py`` turns the same findings into a
non-zero exit for use before a deploy.
"""

from __future__ import annotations

from collections.abc import Mapping

DEV_KEY_MARKER = "_test_"
DEV_FRONTEND_API_SUFFIX = ".clerk.accounts.dev"

# Env vars that hold a Clerk key, across the API (Fly) and the frontend (Vercel).
KEY_VARS = (
    "CLERK_SECRET_KEY",
    "CLERK_PUBLISHABLE_KEY",
    "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY",
)
# Env vars that hold a Clerk URL (issuer / JWKS) on the API.
URL_VARS = ("CLERK_JWT_ISSUER", "CLERK_JWKS_URL")


def clerk_dev_findings(env: Mapping[str, str | None]) -> list[str]:
    """Return one human-readable finding per Clerk value that points at a dev instance.

    Values are never echoed (they are secrets); only the variable name and the reason.
    """
    findings: list[str] = []
    for name in KEY_VARS:
        value = (env.get(name) or "").strip()
        if DEV_KEY_MARKER in value:
            findings.append(f"{name} is a Clerk development key ({DEV_KEY_MARKER})")
    for name in URL_VARS:
        value = (env.get(name) or "").strip().lower()
        if DEV_FRONTEND_API_SUFFIX in value:
            findings.append(f"{name} points at a Clerk development instance")
    return findings


def settings_env(settings: object) -> dict[str, str | None]:
    """Map Settings attributes to the env-var names ``clerk_dev_findings`` expects."""
    return {
        "CLERK_SECRET_KEY": getattr(settings, "clerk_secret_key", None),
        "CLERK_PUBLISHABLE_KEY": getattr(settings, "clerk_publishable_key", None),
        "CLERK_JWT_ISSUER": getattr(settings, "clerk_jwt_issuer", None),
        "CLERK_JWKS_URL": getattr(settings, "clerk_jwks_url", None),
    }
