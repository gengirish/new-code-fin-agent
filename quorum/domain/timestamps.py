"""UTC timestamp serialisation shared by REST and SSE payloads."""

from __future__ import annotations

from datetime import UTC, datetime


def iso_utc(value: object) -> str | None:
    """ISO 8601 in UTC with an explicit offset; naive values are taken as UTC.

    Anything that is not a datetime (None, a bare date, a missing value) gives None,
    so the client shows "—" instead of inventing a time (QA D6).
    """
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()
