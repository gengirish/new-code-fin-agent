"""Clerk Backend API — resolve user details the session token does not carry.

Clerk's default session token has no email claim; a JWT template must add one.
When it is missing we fall back to `GET /v1/users/{id}` so a user row is never
stranded with a synthetic `@users.clerk` address that cannot receive mail.
"""

from __future__ import annotations

import logging
import time
from functools import lru_cache

import httpx

from quorum.config import Settings, get_settings

logger = logging.getLogger(__name__)

_API_BASE = "https://api.clerk.com/v1"
_TIMEOUT_SECONDS = 5.0
# Clerk is on the auth path: don't re-ask on every request when a lookup came
# back empty (unverified email, deleted user, transient 5xx).
_MISS_TTL_SECONDS = 300


class ClerkClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._misses: dict[str, float] = {}

    @property
    def is_configured(self) -> bool:
        return bool((self._settings.clerk_secret_key or "").strip())

    async def get_primary_email(self, clerk_user_id: str) -> str | None:
        """Best-effort primary email for a Clerk user; None if unavailable."""
        if not self.is_configured or not clerk_user_id:
            return None
        if self._miss_is_fresh(clerk_user_id):
            return None

        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                response = await client.get(
                    f"{_API_BASE}/users/{clerk_user_id}",
                    headers={"Authorization": f"Bearer {self._settings.clerk_secret_key}"},
                )
            response.raise_for_status()
            email = _extract_primary_email(response.json())
        except Exception:
            logger.warning(
                "clerk user lookup failed", extra={"clerk_user_id": clerk_user_id}, exc_info=True
            )
            email = None

        if email is None:
            self._misses[clerk_user_id] = time.monotonic()
        else:
            self._misses.pop(clerk_user_id, None)
        return email

    def _miss_is_fresh(self, clerk_user_id: str) -> bool:
        recorded = self._misses.get(clerk_user_id)
        if recorded is None:
            return False
        if time.monotonic() - recorded < _MISS_TTL_SECONDS:
            return True
        self._misses.pop(clerk_user_id, None)
        return False


def _extract_primary_email(payload: dict) -> str | None:
    addresses = payload.get("email_addresses") or []
    primary_id = payload.get("primary_email_address_id")
    for address in addresses:
        if primary_id and address.get("id") == primary_id:
            return (address.get("email_address") or "").strip() or None
    for address in addresses:
        email = (address.get("email_address") or "").strip()
        if email:
            return email
    return None


@lru_cache(maxsize=1)
def get_clerk_client() -> ClerkClient:
    return ClerkClient()
