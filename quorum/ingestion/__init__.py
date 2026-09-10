"""Multi-source financial data ingestion adapters."""

from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceError,
    SourceItem,
    SourceResult,
    VendorError,
    VendorNotConfiguredError,
    VendorRateLimitError,
)
from quorum.ingestion.cache import RedisCache, get_cached, set_cached
from quorum.ingestion.news import NewsSource
from quorum.ingestion.orchestrator import (
    IngestionOrchestratorResult,
    ResilientIngestionOrchestrator,
)
from quorum.ingestion.rate_limit import TokenBucketRateLimiter, acquire
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource

__all__ = [
    "IngestionOrchestratorResult",
    "NoMarketDataError",
    "NewsSource",
    "RedisCache",
    "ResilientIngestionOrchestrator",
    "SECEdgarSource",
    "SocialSource",
    "Source",
    "SourceError",
    "SourceItem",
    "SourceResult",
    "TokenBucketRateLimiter",
    "VendorError",
    "VendorNotConfiguredError",
    "VendorRateLimitError",
    "YahooFinanceSource",
    "acquire",
    "get_cached",
    "set_cached",
]
