---
name: quorum-ingestion
description: Multi-source financial data ingestion with Source interface, evidence provenance spans, Redis caching, and rate limiting for Quorum. Use when fetching Yahoo Finance, SEC EDGAR, news, or social data and persisting evidence rows.
---

# Quorum Data Ingestion

## Source interface

```python
class Source(ABC):
    source_type: str

    @abstractmethod
    async def fetch(self, ticker: str, *, since: datetime | None = None) -> SourceResult: ...

class SourceResult(BaseModel):
    items: list[SourceItem]
    fetched_at: datetime

class SourceItem(BaseModel):
    source_ref: str      # e.g. "10-K:2024:item7:para3"
    span: str            # human-readable locator
    content: str
    metadata: dict
```

## Implementations

| Source | Adapter to port from |
|--------|---------------------|
| Yahoo Finance | `financial-data-ingestion/ingestion/yahoo_finance_api.py` |
| SEC EDGAR | `financial-data-ingestion/ingestion/sec_filings_scraper.py` |
| News | `financial-data-ingestion/ingestion/news_aggregator.py` |
| Reddit/StockTwits | `financial-data-ingestion/ingestion/social/` |

## Orchestrator

Port patterns from `ingestion/resilient_orchestrator.py`:
- Parallel fetch per source
- Retry with exponential backoff
- Redis cache keyed by `(source, ticker, date)`
- Rate limit via Redis token bucket

## Evidence persistence

Every ingested fact → `evidence` row:

```python
Evidence(
    org_id=org_id,
    run_id=run_id,  # optional for batch ingestion
    source_type="sec_filing",
    source_ref="AAPL-10K-2024-item7",
    span="Item 7, paragraph 3",
    content="Revenue increased 8% YoY...",
    embedding=await embed(content),
)
```

## Nightly watchlist job

Worker refreshes watchlist tickers → re-runs thesis → compares to prior → alert if material change.

## Rules

- Never return raw API responses to agents — always normalized `SourceItem`
- Validate ticker symbols before fetch
- Log ingestion runs to `ingestion_runs` table
