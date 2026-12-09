"""``mock_vendor``: a labeled demo vendor that exercises the credentialed path.

NOT a real data source. It returns deterministic, clearly marked synthetic items,
and is registered only when ``QUORUM_MOCK_VENDOR=1`` outside production (see
``quorum.ingestion.registry``). The only credential that "works" is an API key
starting with ``mock-valid``; anything else is rejected like a real vendor would.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import ClassVar

from quorum.ingestion.base import SourceItem, SourceResult, deterministic_seed
from quorum.ingestion.credentialed import (
    CredentialedSource,
    CredentialField,
    SourceCredentials,
    VendorAuthError,
)

MOCK_VENDOR = "mock_vendor"
VALID_KEY_PREFIX = "mock-valid"


class MockVendorSource(CredentialedSource):
    source_type = MOCK_VENDOR
    display_name: ClassVar[str] = "Mock Vendor (demo)"
    description: ClassVar[str] = (
        "Synthetic demo data for exercising the connection framework. "
        f"Use an API key starting with {VALID_KEY_PREFIX!r}. Not real market data."
    )
    credential_fields: ClassVar[tuple[CredentialField, ...]] = (
        CredentialField(name="api_key", label="API key"),
    )
    demo: ClassVar[bool] = True

    async def test_connection(self, credentials: Mapping[str, str]) -> None:
        if not str(credentials.get("api_key", "")).startswith(VALID_KEY_PREFIX):
            raise VendorAuthError("mock vendor rejected the credentials")

    async def fetch_with_credentials(
        self,
        ticker: str,
        *,
        credentials: SourceCredentials,
        since: datetime | None = None,
    ) -> SourceResult:
        await self.test_connection(credentials.values)
        symbol = ticker.upper()
        seed = deterministic_seed(symbol)
        item = SourceItem(
            source_ref=f"mock_vendor:{symbol}:doc-{seed % 1000}",
            span="p1",
            content=(
                f"[MOCK VENDOR - synthetic demo data] Licensed research note for {symbol}: "
                f"management guided revenue growth of {5 + seed % 10}% for next year."
            ),
            metadata={
                "title": f"{symbol} demo research note",
                "published_at": "2026-01-15T00:00:00+00:00",
                # Labeled stub so run data-quality (migration 010) never mistakes it for real data.
                "stub": True,
                "stub_reason": "mock_vendor_demo",
            },
        )
        return self.label_result(
            SourceResult(items=[item], fetched_at=datetime.now(UTC), stub=True)
        )
