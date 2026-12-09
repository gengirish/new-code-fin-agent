"""Sources that run on a customer's own vendor credentials (plan 5b).

A ``CredentialedSource`` never holds credentials itself: the orchestrator passes
the decrypted values, plus the org they belong to, on every fetch. The rules
that make this safe live in the orchestrator and cache, not in each vendor:

* cache keys and rate-limit buckets are scoped to ``org_id`` (licensed data is
  per-org and never shared -- plan 5.2 rule 1);
* error strings stored or logged for these sources are fixed codes, never raw
  exception text (a vendor SDK error can echo a key);
* items are labeled with the vendor (``source_type`` is the vendor key, which is
  what the data-quality labels from migration 010 group on).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar
from uuid import UUID

from quorum.ingestion.base import (
    Source,
    SourceError,
    SourceResult,
    VendorNotConfiguredError,
)


class VendorAuthError(SourceError):
    """The vendor rejected the customer's credentials. Retrying cannot help."""


@dataclass(frozen=True)
class CredentialField:
    """One credential input the connect form must collect."""

    name: str
    label: str
    secret: bool = True


@dataclass(frozen=True)
class SourceCredentials:
    """Decrypted credentials for one org + vendor, for the duration of one fetch."""

    org_id: UUID
    values: Mapping[str, str] = field(repr=False)

    def __repr__(self) -> str:  # never echo values, even via a stray f-string
        return f"SourceCredentials(org_id={self.org_id}, values=<redacted>)"


class CredentialedSource(Source, ABC):
    """Base for licensed, bring-your-own-credentials vendors."""

    #: Vendor key; doubles as the ``source_type`` stored on evidence.
    source_type: str
    display_name: ClassVar[str]
    description: ClassVar[str] = ""
    credential_fields: ClassVar[tuple[CredentialField, ...]]
    #: Per-org fetches allowed per minute (token bucket capacity).
    rate_limit_per_minute: ClassVar[int] = 30
    #: Whether the vendor's terms allow licensed text in shared reports (plan 5.2 rule 2).
    redistributable: ClassVar[bool] = False
    #: True for the demo vendor; the API labels it and production refuses it.
    demo: ClassVar[bool] = False

    async def fetch(self, ticker: str, *, since: datetime | None = None) -> SourceResult:
        raise VendorNotConfiguredError("credentials required")

    @abstractmethod
    async def fetch_with_credentials(
        self,
        ticker: str,
        *,
        credentials: SourceCredentials,
        since: datetime | None = None,
    ) -> SourceResult: ...

    @abstractmethod
    async def test_connection(self, credentials: Mapping[str, str]) -> None:
        """Make a cheap authenticated call. Raise ``VendorAuthError`` if rejected."""

    def validate_fields(self, values: Mapping[str, str]) -> None:
        """Raise ``ValueError`` (field names only, never values) on a malformed payload."""
        expected = {f.name for f in self.credential_fields}
        missing = sorted(n for n in expected if not str(values.get(n, "")).strip())
        unknown = sorted(set(values) - expected)
        if missing or unknown:
            parts = []
            if missing:
                parts.append(f"missing fields: {', '.join(missing)}")
            if unknown:
                parts.append(f"unknown fields: {', '.join(unknown)}")
            raise ValueError("; ".join(parts))

    def mask(self, values: Mapping[str, str]) -> dict[str, str]:
        """Non-reversible display hints per secret field (never the secret itself)."""
        from quorum.infra.secrets_crypto import mask_secret

        return {
            f.name: mask_secret(str(values[f.name])) if f.secret else str(values[f.name])
            for f in self.credential_fields
            if f.name in values
        }

    def label_result(self, result: SourceResult) -> SourceResult:
        """Stamp vendor + license info on every item so evidence keeps its provenance."""
        result.source_type = self.source_type
        for item in result.items:
            item.metadata.setdefault("vendor", self.source_type)
            item.metadata["licensed"] = True
            item.metadata["redistributable"] = self.redistributable
        return result
