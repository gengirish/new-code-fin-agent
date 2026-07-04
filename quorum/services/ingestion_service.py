from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Evidence, IngestionRun
from quorum.infra.db import set_org_context
from quorum.ingestion.base import SourceItem
from quorum.ingestion.news import NewsSource
from quorum.ingestion.orchestrator import (
    IngestionOrchestratorResult,
    ResilientIngestionOrchestrator,
)
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource
from quorum.repositories.evidence import EvidenceRepository
from quorum.repositories.ingestion_run import IngestionRunRepository
from quorum.repositories.market_data import MarketDataRepository
from quorum.repositories.ticker import TickerRepository

_PRICE_SOURCES = frozenset({"yahoo_finance", "price", "market"})
_SEC_SOURCES = frozenset({"sec_edgar", "sec_filing", "sec"})
_NEWS_SOURCES = frozenset({"news", "news_aggregator"})
_SOCIAL_SOURCES = frozenset({"social", "reddit", "stocktwits"})


class IngestionService:
    def __init__(
        self,
        *,
        orchestrator: ResilientIngestionOrchestrator | None = None,
        run_repo: IngestionRunRepository | None = None,
        ticker_repo: TickerRepository | None = None,
        market_repo: MarketDataRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
    ) -> None:
        self._orchestrator = orchestrator or _default_orchestrator()
        self._run_repo = run_repo or IngestionRunRepository()
        self._ticker_repo = ticker_repo or TickerRepository()
        self._market_repo = market_repo or MarketDataRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()

    async def ingest_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        sources: list[str],
        *,
        run_id: UUID | None = None,
    ) -> IngestionRun:
        await set_org_context(session, org_id)
        symbol = ticker.upper().strip()
        run = await self._run_repo.create(
            session,
            org_id=org_id,
            ticker_symbol=symbol,
            sources=sources,
            run_id=run_id or uuid4(),
        )

        try:
            ticker_row = await self._ticker_repo.upsert(session, org_id=org_id, symbol=symbol)
            result = await self._orchestrator.fetch_ticker(symbol, sources)
            stats = await self._persist_result(
                session,
                org_id=org_id,
                run_id=run.id,
                ticker_id=ticker_row.id,
                ticker_symbol=symbol,
                result=result,
            )
            status = self._resolve_status(result, stats)
            await self._run_repo.update_status(session, run.id, status=status, stats=stats)
            await session.refresh(run)
            return run
        except Exception as exc:
            await self._run_repo.update_status(
                session,
                run.id,
                status="failed",
                error_message=str(exc),
            )
            await session.refresh(run)
            raise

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
            }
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
    ) -> Evidence:
        return Evidence(
            org_id=org_id,
            run_id=run_id,
            source_type=source_type,
            source_ref=item.source_ref,
            span=item.span,
            content=item.content,
            metadata_=item.metadata,
            retrieved_at=retrieved_at,
        )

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
            accession = (
                meta.get("accession_no")
                or meta.get("accession_number")
                or item.source_ref
            )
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
        source_stats = stats.get("sources", {})
        if not source_stats:
            return "failed"
        errors = sum(1 for s in source_stats.values() if s.get("error") and s.get("items", 0) == 0)
        if errors == len(source_stats):
            return "failed"
        if errors > 0:
            return "partial"
        return "completed"


def _default_orchestrator() -> ResilientIngestionOrchestrator:
    orchestrator = ResilientIngestionOrchestrator()
    for source in (
        YahooFinanceSource(),
        SECEdgarSource(),
        NewsSource(),
        SocialSource(),
    ):
        orchestrator.register(source)
    return orchestrator
