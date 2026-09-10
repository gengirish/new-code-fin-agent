import asyncio
import logging
from datetime import UTC, datetime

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


class IngestionOrchestratorResult(BaseModel):
    ticker: str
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

    async def fetch_ticker(
        self,
        ticker: str,
        source_types: list[str],
        *,
        since: datetime | None = None,
    ) -> IngestionOrchestratorResult:
        symbol = ticker.upper().strip()
        tasks = [
            self._fetch_source(symbol, source_type, since=since) for source_type in source_types
        ]
        outcomes = await asyncio.gather(*tasks)
        return IngestionOrchestratorResult(
            ticker=symbol,
            by_source=dict(zip(source_types, outcomes, strict=True)),
        )

    async def _fetch_source(
        self,
        ticker: str,
        source_type: str,
        *,
        since: datetime | None,
    ) -> SourceFetchOutcome:
        source = self._sources.get(source_type)
        if source is None:
            return SourceFetchOutcome(
                source_type=source_type,
                error=f"Unknown source: {source_type}",
            )

        cached = await get_cached(source_type, ticker, since=since, settings=self._settings)
        if cached is not None:
            return SourceFetchOutcome(
                source_type=source_type,
                items=cached.items,
                fetched_at=cached.fetched_at,
                from_cache=True,
                attempts=0,
            )

        last_error: str | None = None
        for attempt in range(1, self._max_attempts + 1):
            if not await acquire(source_type, settings=self._settings):
                last_error = "Rate limit exceeded"
                await asyncio.sleep(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
                continue

            try:
                result = await source.fetch(ticker, since=since)
                await set_cached(source_type, ticker, result, since=since, settings=self._settings)
                return SourceFetchOutcome(
                    source_type=source_type,
                    items=result.items,
                    fetched_at=result.fetched_at,
                    attempts=attempt,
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
                )
            except VendorRateLimitError as exc:
                # A throttle must not burn every attempt on exponential sleeps.
                logger.warning(
                    "Ingestion source throttled",
                    extra={"source": source_type, "ticker": ticker, "error": str(exc)},
                )
                return SourceFetchOutcome(
                    source_type=source_type,
                    error="vendor_rate_limited",
                    attempts=attempt,
                )
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "Ingestion fetch failed",
                    extra={
                        "source": source_type,
                        "ticker": ticker,
                        "attempt": attempt,
                        "error": last_error,
                    },
                )
                if attempt < self._max_attempts:
                    await asyncio.sleep(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))

        return SourceFetchOutcome(
            source_type=source_type,
            error=last_error or "Fetch failed",
            attempts=self._max_attempts,
        )
