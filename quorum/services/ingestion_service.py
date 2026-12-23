import logging
import math
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import get_settings
from quorum.domain.benchmarks import benchmark_for
from quorum.domain.data_quality import PRIMARY_MARKET_SOURCE as _PRIMARY_MARKET_SOURCE
from quorum.domain.evidence_time import evidence_published_at
from quorum.domain.models import Evidence, IngestionRun
from quorum.infra.db import set_org_context
from quorum.ingestion.base import SourceItem, ingestion_stub_enabled, json_safe
from quorum.ingestion.exa import TranscriptsSource
from quorum.ingestion.news import NewsSource
from quorum.ingestion.orchestrator import (
    IngestionOrchestratorResult,
    ResilientIngestionOrchestrator,
)
from quorum.ingestion.registry import credentialed_sources
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource, suggest_listings
from quorum.repositories.evidence import EvidenceRepository
from quorum.repositories.ingestion_run import IngestionRunRepository
from quorum.repositories.market_data import MarketDataRepository
from quorum.repositories.ticker import TickerRepository
from quorum.services.data_connection_service import DataConnectionService
from quorum.services.licensed_evidence import apply_license_fields

logger = logging.getLogger(__name__)

_PRICE_SOURCES = frozenset({"yahoo_finance", "price", "market"})
_SEC_SOURCES = frozenset({"sec_edgar", "sec_filing", "sec"})
_NEWS_SOURCES = frozenset({"news", "news_aggregator"})
_SOCIAL_SOURCES = frozenset({"social", "reddit", "stocktwits"})
# Opt-in paid sources: an absent key means "not enabled", not a degraded run.
_OPTIONAL_SOURCES = frozenset({"transcripts"})
_NOT_CONFIGURED = "vendor_not_configured"
_OHLCV_LOOKBACK_DAYS = 400

ListingSearch = Callable[[str], Awaitable[list[dict[str, str]]]]


class IngestionService:
    def __init__(
        self,
        *,
        orchestrator: ResilientIngestionOrchestrator | None = None,
        run_repo: IngestionRunRepository | None = None,
        ticker_repo: TickerRepository | None = None,
        market_repo: MarketDataRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        data_connections: DataConnectionService | None = None,
        listing_search: ListingSearch | None = None,
    ) -> None:
        self._orchestrator = orchestrator or _default_orchestrator()
        self._run_repo = run_repo or IngestionRunRepository()
        self._ticker_repo = ticker_repo or TickerRepository()
        self._market_repo = market_repo or MarketDataRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._connections = data_connections or DataConnectionService()
        self._listing_search = listing_search or suggest_listings

    async def ingest_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        sources: list[str],
        *,
        run_id: UUID | None = None,
        as_of: date | datetime | None = None,
    ) -> IngestionRun:
        """Ingest ``sources`` for ``ticker``; ``as_of`` is the run's trade date.

        Pass ``as_of`` for a past-dated run (None = live) so dated sources are
        bounded to it and the cache never serves a live payload to a backtest.
        """
        await set_org_context(session, org_id)
        symbol = ticker.upper().strip()
        run = await self._run_repo.create(
            session,
            org_id=org_id,
            ticker_symbol=symbol,
            sources=sources,
            run_id=run_id or uuid4(),
        )
        # Durable before any vendor call: no transaction may stay open across the
        # network, and the failure path below needs this row to still exist.
        await session.commit()

        try:
            ticker_row = await self._ticker_repo.upsert(session, org_id=org_id, symbol=symbol)
            # Read before any commit: attributes may expire on commit.
            fetch_kwargs = _fetch_kwargs(as_of, ticker_row.company_name)
            fetch_kwargs.update(await self._licensed_kwargs(session, org_id, sources))
            price_stats = await self._persist_price_history(
                session,
                org_id=org_id,
                ticker_id=ticker_row.id,
                ticker_symbol=symbol,
            )
            # The vendor fan-out is the slowest phase (retries + backoff).
            await session.commit()
            result = await self._orchestrator.fetch_ticker(symbol, sources, **fetch_kwargs)
            suggestions = await self._listing_suggestions(symbol, result)
            stats = await self._persist_result(
                session,
                org_id=org_id,
                run_id=run.id,
                ticker_id=ticker_row.id,
                ticker_symbol=symbol,
                result=result,
            )
            _attach_suggestions(stats, suggestions)
            await self._record_licensed_outcomes(session, org_id, result)
            stats.setdefault("inserted", {})
            stats["inserted"]["price_series"] = stats["inserted"].get(
                "price_series", 0
            ) + price_stats.get("inserted", 0)
            stats["price_history"] = price_stats
            status = self._resolve_status(result, stats)
            await self._run_repo.update_status(
                session, run.id, status=status, stats=stats, org_id=org_id
            )
            await session.refresh(run)
            return run
        except Exception as exc:
            await session.rollback()
            await set_org_context(session, org_id)
            await self._run_repo.update_status(
                session, run.id, status="failed", error_message=str(exc), org_id=org_id
            )
            await session.commit()
            raise

    async def create_pending_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        sources: list[str],
        *,
        run_id: UUID,
    ) -> IngestionRun:
        """Record a run the API has accepted but the worker has not picked up yet."""
        run = await self._run_repo.create(
            session, org_id=org_id, ticker_symbol=ticker, sources=sources, run_id=run_id
        )
        run.status = "pending"
        await session.flush()
        return run

    async def get_run(
        self, session: AsyncSession, org_id: UUID, run_id: UUID
    ) -> IngestionRun | None:
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return None
        return run

    async def mark_run_failed(
        self, session: AsyncSession, run_id: UUID, error_message: str, *, org_id: UUID
    ) -> None:
        await self._run_repo.update_status(
            session, run_id, org_id=org_id, status="failed", error_message=error_message
        )

    async def run_queued_ingestion(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        sources: list[str],
        *,
        run_id: UUID,
        as_of: date | datetime | None = None,
    ) -> None:
        """Worker entry: execute the run the API pre-created, or create it if absent."""
        symbol = ticker.upper().strip()
        existing = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if existing is None:
            await self.ingest_ticker(session, org_id, symbol, sources, run_id=run_id, as_of=as_of)
            return

        existing.status = "running"
        await session.commit()
        try:
            ticker_row = await self._ticker_repo.upsert(session, org_id=org_id, symbol=symbol)
            fetch_kwargs = _fetch_kwargs(as_of, ticker_row.company_name)
            fetch_kwargs.update(await self._licensed_kwargs(session, org_id, sources))
            # No transaction may stay open across the vendor fan-out; see ingest_ticker.
            await session.commit()
            result = await self._orchestrator.fetch_ticker(symbol, sources, **fetch_kwargs)
            suggestions = await self._listing_suggestions(symbol, result)
            stats = await self._persist_result(
                session,
                org_id=org_id,
                run_id=run_id,
                ticker_id=ticker_row.id,
                ticker_symbol=symbol,
                result=result,
            )
            _attach_suggestions(stats, suggestions)
            await self._record_licensed_outcomes(session, org_id, result)
            status = self._resolve_status(result, stats)
            await self._run_repo.update_status(
                session, run_id, status=status, stats=stats, org_id=org_id
            )
        except Exception as exc:
            await session.rollback()
            await set_org_context(session, org_id)
            await self._run_repo.update_status(
                session, run_id, status="failed", error_message=str(exc), org_id=org_id
            )
            await session.commit()
            raise

    async def _listing_suggestions(
        self, symbol: str, result: IngestionOrchestratorResult
    ) -> list[dict[str, str]]:
        """Other listings of ``symbol`` when the market source has no data for it.

        ``TATASTEEL`` -> ``TATASTEEL.NS`` / ``TATASTEEL.BO``. Only probed when the
        primary market source answered "no data"; best effort, never raises.
        """
        outcome = result.by_source.get(_PRIMARY_MARKET_SOURCE)
        if outcome is None or not outcome.no_data or ingestion_stub_enabled():
            return []
        try:
            return await self._listing_search(symbol)
        except Exception as exc:  # a hint must never fail the ingest
            logger.info("Listing suggestions unavailable for %s: %s", symbol, exc)
            return []

    async def _persist_price_history(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        ticker_id: UUID,
        ticker_symbol: str,
    ) -> dict:
        """Fetch OHLCV for the ticker and its benchmark index; store in price_series.

        The benchmark is exchange-aware (quorum.domain.benchmarks.benchmark_for), so
        outcomes for e.g. TATASTEEL.NS are measured against ^NSEI, not SPY.
        """
        benchmark_symbol = benchmark_for(ticker_symbol, default=get_settings().DEFAULT_BENCHMARK)
        if ingestion_stub_enabled():
            rows = _stub_ohlcv_rows(org_id, ticker_id, ticker_symbol)
            benchmark_rows: list[dict] = []
            if ticker_symbol != benchmark_symbol:
                benchmark_ticker = await self._ticker_repo.upsert(
                    session, org_id=org_id, symbol=benchmark_symbol
                )
                benchmark_rows = _stub_ohlcv_rows(org_id, benchmark_ticker.id, benchmark_symbol)
            inserted = await self._market_repo.upsert_price_series(session, rows + benchmark_rows)
            logger.info(
                "price_history source=stub ticker=%s rows=%d inserted=%d",
                ticker_symbol,
                len(rows) + len(benchmark_rows),
                inserted,
            )
            return {"source": "stub", "inserted": inserted, "rows": len(rows) + len(benchmark_rows)}

        if not _yfinance_available():
            logger.warning(
                "price_history skipped ticker=%s reason=yfinance_unavailable",
                ticker_symbol,
            )
            return {"source": "skipped", "inserted": 0, "rows": 0, "reason": "yfinance_unavailable"}

        benchmark_ticker_id: UUID | None = None
        if ticker_symbol != benchmark_symbol:
            benchmark_ticker = await self._ticker_repo.upsert(
                session, org_id=org_id, symbol=benchmark_symbol
            )
            benchmark_ticker_id = benchmark_ticker.id
        # Resolve the rows we write to first, then release the transaction: the two
        # fetches below are network calls (see ingest_ticker).
        await session.commit()

        rows = await _fetch_yfinance_ohlcv(org_id, ticker_id, ticker_symbol)
        benchmark_rows: list[dict] = []
        if benchmark_ticker_id is not None:
            benchmark_rows = await _fetch_yfinance_ohlcv(
                org_id, benchmark_ticker_id, benchmark_symbol
            )
        inserted = await self._market_repo.upsert_price_series(session, rows + benchmark_rows)
        logger.info(
            "price_history source=yfinance ticker=%s rows=%d inserted=%d",
            ticker_symbol,
            len(rows) + len(benchmark_rows),
            inserted,
        )
        return {"source": "yfinance", "inserted": inserted, "rows": len(rows) + len(benchmark_rows)}

    async def _persist_result(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        run_id: UUID,
        ticker_id: UUID,
        ticker_symbol: str,
        result: IngestionOrchestratorResult,
    ) -> dict:
        price_rows: list[dict] = []
        sec_rows: list[dict] = []
        news_rows: list[dict] = []
        social_rows: list[dict] = []
        evidence_rows: list[Evidence] = []
        source_stats: dict[str, dict] = {}

        for source_type, outcome in result.by_source.items():
            source_stats[source_type] = {
                "items": len(outcome.items),
                "error": outcome.error,
                "from_cache": outcome.from_cache,
                "attempts": outcome.attempts,
                "vendor_cost_usd": round(getattr(outcome, "vendor_cost_usd", 0.0) or 0.0, 6),
                "no_data": bool(getattr(outcome, "no_data", False)),
            }
            if source_type in _OPTIONAL_SOURCES and outcome.error == _NOT_CONFIGURED:
                source_stats[source_type]["not_configured"] = True
            if outcome.error and not outcome.items:
                continue

            for item in outcome.items:
                evidence_rows.append(
                    self._evidence_from_item(
                        org_id=org_id,
                        run_id=run_id,
                        source_type=source_type,
                        item=item,
                        retrieved_at=outcome.fetched_at or result.fetched_at,
                        licensed=getattr(outcome, "licensed", False),
                    )
                )
                self._route_market_row(
                    source_type=source_type,
                    org_id=org_id,
                    ticker_id=ticker_id,
                    ticker_symbol=ticker_symbol,
                    item=item,
                    price_rows=price_rows,
                    sec_rows=sec_rows,
                    news_rows=news_rows,
                    social_rows=social_rows,
                )

        price_count = await self._market_repo.bulk_insert_price_series(session, price_rows)
        sec_count = await self._market_repo.bulk_insert_sec_filings(session, sec_rows)
        news_count = await self._market_repo.bulk_insert_news(session, news_rows)
        social_count = await self._market_repo.bulk_insert_social(session, social_rows)
        await self._evidence_repo.create_batch(session, evidence_rows)

        return {
            "sources": source_stats,
            "vendor_cost_usd": round(
                sum(s.get("vendor_cost_usd", 0.0) for s in source_stats.values()), 6
            ),
            "as_of": result.as_of.isoformat() if getattr(result, "as_of", None) else None,
            "inserted": {
                "price_series": price_count,
                "sec_filings": sec_count,
                "news_articles": news_count,
                "social_posts": social_count,
                "evidence": len(evidence_rows),
            },
        }

    def _evidence_from_item(
        self,
        *,
        org_id: UUID,
        run_id: UUID,
        source_type: str,
        item: SourceItem,
        retrieved_at: datetime,
        licensed: bool = False,
    ) -> Evidence:
        evidence = Evidence(
            org_id=org_id,
            run_id=run_id,
            source_type=source_type,
            source_ref=item.source_ref,
            span=item.span,
            content=item.content,
            metadata_=json_safe(item.metadata),
            published_at=evidence_published_at(source_type, item.metadata),
            retrieved_at=retrieved_at,
        )
        if licensed:
            apply_license_fields(evidence, item, vendor=source_type)
        return evidence

    async def _licensed_kwargs(
        self, session: AsyncSession, org_id: UUID, sources: list[str]
    ) -> dict[str, Any]:
        """Org id + decrypted credentials for any requested credentialed source.

        Empty (so orchestrator doubles with the old signature still work) when the
        run asks for no credentialed source.
        """
        names_fn = getattr(self._orchestrator, "credentialed_source_types", None)
        names = names_fn(sources) if names_fn else []
        if not names:
            return {}
        credentials = await self._connections.resolve_credentials(session, org_id, names)
        return {"org_id": org_id, "credentials": credentials}

    async def _record_licensed_outcomes(
        self, session: AsyncSession, org_id: UUID, result: IngestionOrchestratorResult
    ) -> None:
        """Feed each credentialed source's fetch result back to its connection status."""
        outcomes = {
            name: (outcome.error if outcome.error and not outcome.items else None)
            for name, outcome in result.by_source.items()
            if getattr(outcome, "licensed", False)
        }
        if outcomes:
            await self._connections.record_sync(session, org_id, outcomes)

    def _route_market_row(
        self,
        *,
        source_type: str,
        org_id: UUID,
        ticker_id: UUID,
        ticker_symbol: str,
        item: SourceItem,
        price_rows: list[dict],
        sec_rows: list[dict],
        news_rows: list[dict],
        social_rows: list[dict],
    ) -> None:
        meta = item.metadata
        if source_type in _PRICE_SOURCES:
            if "date" not in meta:
                return
            price_rows.append(
                {
                    "org_id": org_id,
                    "ticker_id": ticker_id,
                    "date": meta["date"],
                    "open": meta.get("open"),
                    "high": meta.get("high"),
                    "low": meta.get("low"),
                    "close": meta.get("close"),
                    "volume": meta.get("volume"),
                }
            )
        elif source_type in _SEC_SOURCES:
            accession = meta.get("accession_no") or meta.get("accession_number") or item.source_ref
            sec_rows.append(
                {
                    "org_id": org_id,
                    "ticker_symbol": ticker_symbol,
                    "form_type": meta.get("form_type", "unknown"),
                    "filed_at": meta.get("filed_at") or meta.get("filing_date"),
                    "accession_no": accession,
                    "url": meta.get("url"),
                    "raw_metadata": meta,
                }
            )
        elif source_type in _NEWS_SOURCES:
            url = meta.get("url")
            if not url:
                return
            news_rows.append(
                {
                    "org_id": org_id,
                    "ticker_symbol": ticker_symbol,
                    "title": meta.get("title") or item.span or item.source_ref,
                    "url": url,
                    "published_at": meta.get("published_at"),
                    "source_name": meta.get("source_name") or meta.get("source"),
                    "summary": meta.get("summary") or item.content,
                }
            )
        elif source_type in _SOCIAL_SOURCES:
            post_id = meta.get("post_id") or item.source_ref.rsplit(":", 1)[-1]
            platform = meta.get("platform") or source_type
            social_rows.append(
                {
                    "org_id": org_id,
                    "ticker_symbol": ticker_symbol,
                    "platform": platform,
                    "post_id": post_id,
                    "content": item.content,
                    "posted_at": meta.get("posted_at") or meta.get("created_at"),
                    "metadata": meta,
                }
            )

    @staticmethod
    def _resolve_status(result: IngestionOrchestratorResult, stats: dict) -> str:
        # An opt-in source without a key was never enabled; it is not a failure.
        source_stats = {
            name: s for name, s in stats.get("sources", {}).items() if not s.get("not_configured")
        }
        if not source_stats:
            return "failed"
        errors = sum(1 for s in source_stats.values() if s.get("error") and s.get("items", 0) == 0)
        if errors == len(source_stats):
            return "failed"
        if errors > 0:
            return "partial"
        return "completed"


def _yfinance_available() -> bool:
    try:
        import yfinance  # noqa: F401

        return True
    except ImportError:
        return False


def _stub_ohlcv_rows(org_id: UUID, ticker_id: UUID, symbol: str) -> list[dict]:
    from quorum.ingestion.base import deterministic_seed

    seed = deterministic_seed(symbol)
    end = datetime.now(UTC).date()
    start = end - timedelta(days=_OHLCV_LOOKBACK_DAYS)
    rows: list[dict] = []
    price = round(50.0 + (seed % 450), 2)
    current = start
    day_index = 0
    while current <= end:
        if current.weekday() < 5:
            drift = ((seed + day_index) % 21 - 10) / 1000
            close = round(price * (1 + drift), 4)
            open_price = round(close * (1 - drift / 2), 4)
            high = round(max(open_price, close) * 1.01, 4)
            low = round(min(open_price, close) * 0.99, 4)
            rows.append(
                {
                    "org_id": org_id,
                    "ticker_id": ticker_id,
                    "date": current,
                    "open": open_price,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": (seed + day_index) % 5_000_000 + 100_000,
                }
            )
            price = close
            day_index += 1
        current += timedelta(days=1)
    return rows


async def _fetch_yfinance_ohlcv(org_id: UUID, ticker_id: UUID, symbol: str) -> list[dict]:
    import asyncio

    return await asyncio.to_thread(_fetch_yfinance_ohlcv_sync, org_id, ticker_id, symbol)


def _fetch_yfinance_ohlcv_sync(org_id: UUID, ticker_id: UUID, symbol: str) -> list[dict]:
    import yfinance as yf

    end = datetime.now(UTC).date() + timedelta(days=1)
    start = end - timedelta(days=_OHLCV_LOOKBACK_DAYS)
    history = yf.Ticker(symbol).history(start=start, end=end, auto_adjust=False)
    rows: list[dict] = []
    for ts, row in history.iterrows():
        bar_date = ts.date() if hasattr(ts, "date") else ts.to_pydatetime().date()
        # yfinance marks missing bars with NaN, which is not None and which Postgres
        # stores happily; a NaN close then poisons every return computed from it (D1).
        close = _finite_or_none(row.get("Close"))
        if close is None:
            continue
        volume = _finite_or_none(row.get("Volume"))
        rows.append(
            {
                "org_id": org_id,
                "ticker_id": ticker_id,
                "date": bar_date,
                "open": _finite_or_none(row.get("Open")),
                "high": _finite_or_none(row.get("High")),
                "low": _finite_or_none(row.get("Low")),
                "close": close,
                "volume": int(volume) if volume is not None else None,
            }
        )
    return rows


def _finite_or_none(value: Any) -> float | None:
    """A float for real numbers; None for missing, NaN or infinite values."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _default_orchestrator() -> ResilientIngestionOrchestrator:
    orchestrator = ResilientIngestionOrchestrator()
    for source in (
        YahooFinanceSource(),
        SECEdgarSource(),
        NewsSource(),
        SocialSource(),
        TranscriptsSource(),
        *credentialed_sources(),
    ):
        orchestrator.register(source)
    return orchestrator


def _fetch_kwargs(as_of: date | datetime | None, company_name: str | None) -> dict[str, Any]:
    """Only the set values, so orchestrator doubles with the old signature still work."""
    extra: dict[str, Any] = {}
    if as_of is not None:
        extra["as_of"] = as_of
    if company_name:
        extra["company_name"] = company_name
    return extra


def _attach_suggestions(stats: dict, suggestions: list[dict[str, str]]) -> None:
    """Record "did you mean" listings on the market source's stats entry."""
    if not suggestions:
        return
    entry = stats.get("sources", {}).get(_PRIMARY_MARKET_SOURCE)
    if entry is not None:
        entry["suggestions"] = suggestions
