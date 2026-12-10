import asyncio
import inspect
import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from quorum.config import Settings, get_settings
from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceItem,
    VendorNotConfiguredError,
    VendorRateLimitError,
)
from quorum.ingestion.cache import get_cached, set_cached
from quorum.ingestion.credentialed import (
    CredentialedSource,
    SourceCredentials,
    VendorAuthError,
)
from quorum.ingestion.date_window import parse_as_of
from quorum.ingestion.rate_limit import acquire

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
BASE_BACKOFF_SECONDS = 1.0


class SourceFetchOutcome(BaseModel):
    source_type: str
    items: list[SourceItem] = Field(default_factory=list)
    fetched_at: datetime | None = None
    error: str | None = None
    from_cache: bool = False
    attempts: int = 0
    # Paid-vendor spend incurred by THIS fetch (0 on a cache hit — nothing was spent).
    vendor_cost_usd: float = 0.0
    # True for credentialed (customer-licensed) sources: their data is per-org.
    licensed: bool = False
    # The vendor answered and has nothing for this symbol (``NoMarketDataError``),
    # as opposed to never answering. Lets callers tell "declined" from "degraded".
    no_data: bool = False


class IngestionOrchestratorResult(BaseModel):
    ticker: str
    as_of: date | None = None
    by_source: dict[str, SourceFetchOutcome] = Field(default_factory=dict)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ResilientIngestionOrchestrator:
    def __init__(
        self,
        sources: dict[str, Source] | None = None,
        *,
        settings: Settings | None = None,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> None:
        self._sources = sources or {}
        self._settings = settings or get_settings()
        self._max_attempts = max_attempts

    def register(self, source: Source) -> None:
        self._sources[source.source_type] = source

    def credentialed_source_types(self, source_types: list[str]) -> list[str]:
        """The requested sources that need the org's own credentials."""
        return [
            name for name in source_types if isinstance(self._sources.get(name), CredentialedSource)
        ]

    async def fetch_ticker(
        self,
        ticker: str,
        source_types: list[str],
        *,
        since: datetime | None = None,
        as_of: date | datetime | None = None,
        company_name: str | None = None,
        org_id: UUID | None = None,
        credentials: Mapping[str, Mapping[str, str]] | None = None,
    ) -> IngestionOrchestratorResult:
        """Fan out to ``source_types``.

        ``as_of`` (the run's trade date; None = live) bounds dated content from
        above and partitions the cache. ``company_name`` improves free-text search
        queries. Both are passed only to sources whose ``fetch`` accepts them.

        ``org_id`` + ``credentials`` (vendor -> decrypted values) are consumed only by
        ``CredentialedSource`` entries; a credentialed source with no credentials
        reports ``vendor_not_connected``. Public sources ignore both.
        """
        symbol = ticker.upper().strip()
        as_of_date = parse_as_of(as_of)
        tasks = [
            self._fetch_source(
                symbol,
                source_type,
                since=since,
                as_of=as_of_date,
                company_name=company_name,
                org_id=org_id,
                credentials=(credentials or {}).get(source_type),
            )
            for source_type in source_types
        ]
        outcomes = await asyncio.gather(*tasks)
        return IngestionOrchestratorResult(
            ticker=symbol,
            as_of=as_of_date,
            by_source=dict(zip(source_types, outcomes, strict=True)),
        )

    async def _fetch_source(
        self,
        ticker: str,
        source_type: str,
        *,
        since: datetime | None,
        as_of: date | None = None,
        company_name: str | None = None,
        org_id: UUID | None = None,
        credentials: Mapping[str, str] | None = None,
    ) -> SourceFetchOutcome:
        source = self._sources.get(source_type)
        if source is None:
            return SourceFetchOutcome(
                source_type=source_type,
                error=f"Unknown source: {source_type}",
            )

        # Licensed data is per-org: scope cache + rate limit to the org, never share.
        licensed = isinstance(source, CredentialedSource)
        creds: SourceCredentials | None = None
        if licensed:
            if org_id is None or not credentials:
                return SourceFetchOutcome(
                    source_type=source_type, error="vendor_not_connected", licensed=True
                )
            creds = SourceCredentials(org_id=org_id, values=credentials)
        scope = org_id if licensed else None
        # Public sources call the cache helpers exactly as before (no org kwarg).
        scoped: dict[str, Any] = {} if scope is None else {"org_id": scope}

        cached = await get_cached(
            source_type, ticker, since=since, as_of=as_of, settings=self._settings, **scoped
        )
        if cached is not None:
            return SourceFetchOutcome(
                source_type=source_type,
                items=cached.items,
                fetched_at=cached.fetched_at,
                from_cache=True,
                attempts=0,
                licensed=licensed,
            )

        last_error: str | None = None
        for attempt in range(1, self._max_attempts + 1):
            limit = source.rate_limit_per_minute if isinstance(source, CredentialedSource) else 30
            if not await acquire(source_type, limit=limit, settings=self._settings, **scoped):
                last_error = "Rate limit exceeded"
                await asyncio.sleep(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
                continue

            try:
                if isinstance(source, CredentialedSource) and creds is not None:
                    extra = _supported_kwargs(
                        source, as_of=as_of, company_name=company_name, fn="fetch_with_credentials"
                    )
                    result = await source.fetch_with_credentials(
                        ticker, credentials=creds, since=since, **extra
                    )
                else:
                    extra = _supported_kwargs(source, as_of=as_of, company_name=company_name)
                    result = await source.fetch(ticker, since=since, **extra)
                await set_cached(
                    source_type,
                    ticker,
                    result,
                    since=since,
                    as_of=as_of,
                    settings=self._settings,
                    **scoped,
                )
                return SourceFetchOutcome(
                    source_type=source_type,
                    items=result.items,
                    fetched_at=result.fetched_at,
                    attempts=attempt,
                    vendor_cost_usd=result.vendor_cost_usd,
                    licensed=licensed,
                )
            except NoMarketDataError as exc:
                # The vendor answered; it just has nothing. Retrying cannot change
                # that, and the caller needs to tell this apart from a transport
                # fault — so carry both symbols and the vendor's own detail.
                queried = f" (queried as {exc.canonical!r})" if exc.canonical != exc.symbol else ""
                return SourceFetchOutcome(
                    source_type=source_type,
                    error=f"no data for {exc.symbol!r}{queried}"
                    + (f": {exc.detail}" if exc.detail else ""),
                    attempts=attempt,
                    vendor_cost_usd=exc.vendor_cost_usd,
                    licensed=licensed,
                    no_data=True,
                )
            except VendorAuthError:
                # Rejected credentials: retrying only risks a vendor lockout. Fixed code,
                # never the exception text (vendor errors can echo a key).
                logger.warning(
                    "Credentialed source rejected credentials",
                    extra={"source": source_type, "ticker": ticker, "org_id": str(org_id)},
                )
                return SourceFetchOutcome(
                    source_type=source_type,
                    error="vendor_auth_failed",
                    attempts=attempt,
                    licensed=True,
                )
            except VendorNotConfiguredError as exc:
                # Retrying a missing API key is pure latency.
                logger.warning(
                    "Ingestion source not configured",
                    extra={"source": source_type, "ticker": ticker, "error": str(exc)},
                )
                return SourceFetchOutcome(
                    source_type=source_type,
                    error="vendor_not_configured",
                    attempts=attempt,
                    licensed=licensed,
                )
            except VendorRateLimitError as exc:
                # A throttle must not burn every attempt on exponential sleeps.
                logger.warning(
                    "Ingestion source throttled",
                    extra={
                        "source": source_type,
                        "ticker": ticker,
                        "error": type(exc).__name__ if licensed else str(exc),
                    },
                )
                return SourceFetchOutcome(
                    source_type=source_type,
                    error="vendor_rate_limited",
                    attempts=attempt,
                    licensed=licensed,
                )
            except Exception as exc:
                # Credentialed sources: never surface raw exception text (may hold a secret).
                last_error = "fetch_failed" if licensed else str(exc)
                logger.warning(
                    "Ingestion fetch failed",
                    extra={
                        "source": source_type,
                        "ticker": ticker,
                        "attempt": attempt,
                        "error": type(exc).__name__ if licensed else last_error,
                    },
                )
                if attempt < self._max_attempts:
                    await asyncio.sleep(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))

        return SourceFetchOutcome(
            source_type=source_type,
            error=last_error or "Fetch failed",
            attempts=self._max_attempts,
            licensed=licensed,
        )


def _supported_kwargs(source: Source, *, fn: str = "fetch", **candidates: Any) -> dict[str, Any]:
    """The non-None ``candidates`` that ``source.fetch`` declares (or **kwargs).

    Lets as-of-aware sources opt in without changing every ``Source`` subclass.
    """
    try:
        params = inspect.signature(getattr(source, fn)).parameters
    except (TypeError, ValueError):
        return {}
    accepts_any = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    return {
        name: value
        for name, value in candidates.items()
        if value is not None and (accepts_any or name in params)
    }
