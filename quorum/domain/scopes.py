"""API-key scopes. Pure domain: no framework imports."""

from __future__ import annotations

from collections.abc import Iterable

RUNS_READ = "runs:read"
RUNS_WRITE = "runs:write"
JOURNAL_READ = "journal:read"
EVIDENCE_READ = "evidence:read"

# Legacy umbrella scope issued before granular scopes existed.
LEGACY_READ = "read"

READ_SCOPES: frozenset[str] = frozenset({RUNS_READ, JOURNAL_READ, EVIDENCE_READ})
ALL_SCOPES: frozenset[str] = READ_SCOPES | {RUNS_WRITE}
ISSUABLE_SCOPES: frozenset[str] = ALL_SCOPES | {LEGACY_READ}


def expand_scopes(scopes: Iterable[str]) -> frozenset[str]:
    """Granted scopes with the legacy ``read`` expanded to every read scope."""
    granted = {str(scope) for scope in scopes}
    if LEGACY_READ in granted:
        granted |= READ_SCOPES
    return frozenset(granted)


def unknown_scopes(scopes: Iterable[str]) -> list[str]:
    return sorted({str(scope) for scope in scopes} - ISSUABLE_SCOPES)
