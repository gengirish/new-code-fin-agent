import logging
from uuid import UUID

from quorum.config import get_settings
from quorum.infra.db import get_session_factory, set_org_context
from quorum.ingestion.news import NewsSource
from quorum.ingestion.orchestrator import ResilientIngestionOrchestrator
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.yahoo import YahooFinanceSource
from quorum.repositories.ingestion_run import IngestionRunRepository
from quorum.services.analysis_service import AnalysisService
from quorum.services.ingestion_service import IngestionService

logger = logging.getLogger(__name__)


def _build_orchestrator() -> ResilientIngestionOrchestrator:
    orchestrator = ResilientIngestionOrchestrator(settings=get_settings())
    for source in (YahooFinanceSource(), SECEdgarSource(), NewsSource()):
        orchestrator.register(source)
    return orchestrator


async def health_check_task(ctx: dict) -> dict[str, str]:
    """Stub worker task to verify Arq wiring and Redis connectivity."""
    logger.info("health_check_task running")
    return {"status": "ok"}


async def ingest_ticker_task(
    ctx: dict,
    run_id: str,
    org_id: str,
    ticker: str,
    sources: list[str] | None = None,
) -> dict[str, str]:
    """Execute ingestion for a ticker and persist evidence rows."""
    settings = get_settings()
    factory = get_session_factory(settings)
    run_uuid = UUID(run_id)
    org_uuid = UUID(org_id)
    source_list = sources or ["yahoo_finance", "sec_edgar", "news"]
    symbol = ticker.upper().strip()

    service = IngestionService(orchestrator=_build_orchestrator())
    run_repo = IngestionRunRepository()

    async with factory() as session:
        await set_org_context(session, org_uuid)
        existing = await run_repo.get_by_id(session, run_uuid)

        if existing is not None:
            existing.status = "running"
            await session.flush()
            try:
                ticker_row = await service._ticker_repo.upsert(
                    session,
                    org_id=org_uuid,
                    symbol=symbol,
                )
                result = await service._orchestrator.fetch_ticker(symbol, source_list)
                stats = await service._persist_result(
                    session,
                    org_id=org_uuid,
                    run_id=run_uuid,
                    ticker_id=ticker_row.id,
                    ticker_symbol=symbol,
                    result=result,
                )
                status = service._resolve_status(result, stats)
                await run_repo.update_status(session, run_uuid, status=status, stats=stats)
            except Exception as exc:
                await run_repo.update_status(
                    session,
                    run_uuid,
                    status="failed",
                    error_message=str(exc),
                )
                await session.commit()
                raise
        else:
            await service.ingest_ticker(
                session,
                org_uuid,
                symbol,
                source_list,
                run_id=run_uuid,
            )

        await session.commit()

    logger.info(
        "ingest_ticker_task completed",
        extra={"run_id": run_id, "org_id": org_id, "ticker": symbol},
    )
    return {"status": "ok", "run_id": run_id}


async def run_analysis_task(
    ctx: dict,
    run_id: str,
    org_id: str,
    ticker: str,
) -> dict[str, str]:
    """Execute a LangGraph analysis run and persist claims/steps/debates."""
    settings = get_settings()
    factory = get_session_factory(settings)
    run_uuid = UUID(run_id)
    org_uuid = UUID(org_id)
    symbol = ticker.upper().strip()

    service = AnalysisService(settings=settings)

    async with factory() as session:
        await set_org_context(session, org_uuid)
        await service.execute_run(session, org_uuid, run_uuid)
        await session.commit()

    logger.info(
        "run_analysis_task completed",
        extra={"run_id": run_id, "org_id": org_id, "ticker": symbol},
    )
    return {"status": "ok", "run_id": run_id}
