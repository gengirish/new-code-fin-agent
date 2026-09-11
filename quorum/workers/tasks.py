import asyncio
import contextlib
import logging
from typing import Any
from uuid import UUID, uuid4

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy import select

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.agents.stream import publish_run_event
from quorum.config import get_settings
from quorum.domain.models import Organization
from quorum.infra.db import get_session_factory, set_org_context
from quorum.infra.email_client import get_email_client
from quorum.infra.redis_client import get_redis
from quorum.ingestion.news import NewsSource
from quorum.ingestion.orchestrator import ResilientIngestionOrchestrator
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.social import SocialSource
from quorum.ingestion.yahoo import YahooFinanceSource
from quorum.repositories.ingestion_run import IngestionRunRepository
from quorum.services.alert_service import AlertService
from quorum.services.analysis_service import AnalysisService
from quorum.services.auth_service import is_placeholder_email
from quorum.services.ingestion_service import IngestionService
from quorum.services.memory_service import MemoryService
from quorum.services.report_service import ReportService
from quorum.services.watchlist_service import WatchlistService

logger = logging.getLogger(__name__)

DEFAULT_SOURCES = ["yahoo_finance", "sec_edgar", "news", "social"]


def _build_orchestrator() -> ResilientIngestionOrchestrator:
    orchestrator = ResilientIngestionOrchestrator(settings=get_settings())
    for source in (
        YahooFinanceSource(),
        SECEdgarSource(),
        NewsSource(),
        SocialSource(),
    ):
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
    source_list = sources or list(DEFAULT_SOURCES)
    symbol = ticker.upper().strip()

    service = IngestionService(orchestrator=_build_orchestrator())
    run_repo = IngestionRunRepository()

    async with factory() as session:
        await set_org_context(session, org_uuid)
        existing = await run_repo.get_by_id(session, run_uuid)

        if existing is not None:
            existing.status = "running"
            await session.commit()
            try:
                ticker_row = await service._ticker_repo.upsert(
                    session,
                    org_id=org_uuid,
                    symbol=symbol,
                )
                # No transaction may stay open across the vendor fan-out; see
                # IngestionService.ingest_ticker.
                await session.commit()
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
                await session.rollback()
                await set_org_context(session, org_uuid)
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


async def watchlist_item_reanalyze_task(
    ctx: dict,
    org_id: str,
    item_id: str,
    ticker: str,
) -> dict[str, str]:
    """Re-ingest and re-analyze a single watchlist ticker; emit thesis_changed alerts."""
    settings = get_settings()
    factory = get_session_factory(settings)
    org_uuid = UUID(org_id)
    item_uuid = UUID(item_id)
    symbol = ticker.upper().strip()

    ingestion_run_id = uuid4()
    analysis_run_id = uuid4()

    ingestion_service = IngestionService(orchestrator=_build_orchestrator())
    analysis_service = AnalysisService(settings=settings)
    alert_service = AlertService()

    async with factory() as session:
        await set_org_context(session, org_uuid)
        await ingestion_service.ingest_ticker(
            session,
            org_uuid,
            symbol,
            DEFAULT_SOURCES,
            run_id=ingestion_run_id,
        )
        await analysis_service.create_run(
            session,
            org_uuid,
            symbol,
            run_id=analysis_run_id,
            source="watchlist_autopilot",
        )
        await session.commit()

    await run_analysis_task(ctx, str(analysis_run_id), org_id, symbol)

    async with factory() as session:
        await set_org_context(session, org_uuid)
        alert = await alert_service.check_thesis_changed(
            session,
            org_uuid,
            watchlist_item_id=item_uuid,
            new_run_id=analysis_run_id,
        )
        await session.commit()
        if alert is not None:
            logger.info(
                "thesis_changed alert created",
                extra={"org_id": org_id, "item_id": item_id, "alert_id": str(alert.id)},
            )
            await alert_service.notify_thesis_changed(alert)

    return {
        "status": "ok",
        "ingestion_run_id": str(ingestion_run_id),
        "analysis_run_id": str(analysis_run_id),
    }


async def watchlist_autopilot_task(ctx: dict) -> dict[str, int]:
    """Nightly: enqueue re-analysis for every watchlist ticker across active orgs."""
    settings = get_settings()
    factory = get_session_factory(settings)
    watchlist_service = WatchlistService()
    enqueued = 0

    async with factory() as session:
        result = await session.execute(
            select(Organization.id).where(Organization.is_active.is_(True))
        )
        org_ids = list(result.scalars().all())

    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        for org_uuid in org_ids:
            async with factory() as session:
                items = await watchlist_service.list_all_items_for_org(session, org_uuid)
                for item in items:
                    await pool.enqueue_job(
                        "watchlist_item_reanalyze_task",
                        str(org_uuid),
                        str(item.id),
                        item.ticker_symbol,
                    )
                    enqueued += 1
    finally:
        await pool.aclose()

    logger.info("watchlist_autopilot_task enqueued %d jobs", enqueued)
    return {"enqueued": enqueued}


async def _maybe_auto_resume_stub(
    session,
    service: AnalysisService,
    org_id: UUID,
    run_id: UUID,
) -> None:
    """In stub/dev mode, auto-approve HITL so E2E runs complete without manual review."""
    run = await service.get_run(session, org_id, run_id)
    if run is None or run.status != "awaiting_review":
        return
    if not (stub_mode_enabled() or run.mode == "stub"):
        return

    action = "hold"
    conviction = 0.5
    interrupt = await service.get_interrupt_state(session, org_id, run_id)
    if interrupt and interrupt.draft_decision:
        draft = interrupt.draft_decision
        action = str(draft.get("action") or "hold")
        conviction = float(draft.get("confidence", 0.5))

    await service.resume_run(
        session,
        org_id,
        run_id,
        action=action,
        conviction=conviction,
    )


async def _fail_run_after_cancel(
    factory: Any,
    service: AnalysisService,
    settings: Any,
    org_uuid: UUID,
    run_uuid: UUID,
    run_id: str,
    message: str,
) -> None:
    """Mark an abandoned run failed, using a session of its own.

    Runs while the parent task is being torn down, so it must not reuse that
    task's session — that connection is already unwinding.
    """
    try:
        async with factory() as session:
            await set_org_context(session, org_uuid)
            run = await service.get_run(session, org_uuid, run_uuid)
            if run is not None and run.status not in ("completed", "failed", "cancelled"):
                await service._run_repo.update_status(
                    session,
                    run_uuid,
                    status="failed",
                    error_message=message,
                )
            await session.commit()
    except Exception:
        logger.exception("Could not mark cancelled run %s as failed", run_id)
        return
    try:
        await publish_run_event(
            get_redis(settings),
            run_id,
            {"type": "run_failed", "status": "failed", "error": message},
        )
    except Exception:
        logger.warning("Failed to publish run_failed event for cancelled run %s", run_id)


async def run_analysis_task(
    ctx: dict,
    run_id: str,
    org_id: str,
    ticker: str,
) -> dict[str, str]:
    """Ingest ticker evidence, then execute LangGraph analysis and persist results."""
    settings = get_settings()
    factory = get_session_factory(settings)
    run_uuid = UUID(run_id)
    org_uuid = UUID(org_id)
    symbol = ticker.upper().strip()

    ingestion_service = IngestionService(orchestrator=_build_orchestrator())
    service = AnalysisService(settings=settings)

    async with factory() as session:
        await set_org_context(session, org_uuid)
        try:
            await ingestion_service.ingest_ticker(
                session,
                org_uuid,
                symbol,
                DEFAULT_SOURCES,
                run_id=uuid4(),
            )
            await service.execute_run(session, org_uuid, run_uuid)
            await _maybe_auto_resume_stub(session, service, org_uuid, run_uuid)
        except asyncio.CancelledError:
            # Arq enforces job_timeout by cancelling this coroutine. CancelledError is a
            # BaseException, so the handler below never sees it and the run would sit at
            # its pre-run status forever. Shield the status write so it survives teardown,
            # then let the cancellation continue unchanged.
            message = "Run cancelled by the worker (job timeout or shutdown)"
            logger.warning("run_analysis_task cancelled for run %s", run_id)
            cleanup = asyncio.create_task(
                _fail_run_after_cancel(
                    factory, service, settings, org_uuid, run_uuid, run_id, message
                )
            )
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.shield(cleanup)
            raise
        except Exception as exc:
            await session.rollback()
            await set_org_context(session, org_uuid)
            run = await service.get_run(session, org_uuid, run_uuid)
            if run is not None and run.status not in ("completed", "failed", "cancelled"):
                await service._run_repo.update_status(
                    session,
                    run_uuid,
                    status="failed",
                    error_message=str(exc),
                )
            await session.commit()
            try:
                redis_client = get_redis(settings)
                await publish_run_event(
                    redis_client,
                    run_id,
                    {"type": "run_failed", "status": "failed", "error": str(exc)},
                )
            except Exception:
                logger.warning("Failed to publish run_failed event for %s", run_id)
            raise
        await session.commit()

    logger.info(
        "run_analysis_task completed",
        extra={"run_id": run_id, "org_id": org_id, "ticker": symbol},
    )
    return {"status": "ok", "run_id": run_id}


async def schedule_due_outcome_measurements_task(ctx: dict) -> dict[str, int]:
    """Daily cron: enqueue measure_outcomes_task for decisions with due horizons."""
    service = MemoryService()
    return await service.enqueue_due_outcome_measurements()


async def measure_outcomes_task(
    ctx: dict,
    decision_id: str,
    org_id: str,
) -> dict[str, str | list[str]]:
    """Measure due outcomes for a decision and generate a lesson when outcomes exist."""
    settings = get_settings()
    factory = get_session_factory(settings)
    decision_uuid = UUID(decision_id)
    org_uuid = UUID(org_id)

    service = MemoryService()
    outcome_ids: list[str] = []

    async with factory() as session:
        await set_org_context(session, org_uuid)
        created = await service.measure_outcomes(session, org_uuid, decision_uuid)
        outcome_ids = [str(oid) for oid in created]
        if created:
            await service.generate_lesson(session, org_uuid, decision_uuid)
        await session.commit()

    logger.info(
        "measure_outcomes_task completed",
        extra={"decision_id": decision_id, "org_id": org_id, "outcomes": outcome_ids},
    )
    return {"status": "ok", "decision_id": decision_id, "outcome_ids": outcome_ids}


async def generate_lesson_task(
    ctx: dict,
    decision_id: str,
    org_id: str,
) -> dict[str, str]:
    """Generate reflection lesson for a decision after outcomes are measured."""
    settings = get_settings()
    factory = get_session_factory(settings)
    decision_uuid = UUID(decision_id)
    org_uuid = UUID(org_id)

    service = MemoryService()
    lesson_id: str | None = None

    async with factory() as session:
        await set_org_context(session, org_uuid)
        created = await service.generate_lesson(session, org_uuid, decision_uuid)
        lesson_id = str(created) if created else None
        await session.commit()

    logger.info(
        "generate_lesson_task completed",
        extra={"decision_id": decision_id, "org_id": org_id, "lesson_id": lesson_id},
    )
    return {"status": "ok", "decision_id": decision_id, "lesson_id": lesson_id or ""}


async def send_report_email_task(
    ctx: dict,
    report_id: str,
    org_id: str,
    to_email: str,
) -> dict[str, str]:
    """Email a generated report PDF to the requesting analyst."""
    if is_placeholder_email(to_email):
        logger.warning(
            "send_report_email_task skipped: undeliverable placeholder address",
            extra={"report_id": report_id, "org_id": org_id, "to_email": to_email},
        )
        return {"status": "skipped", "reason": "placeholder_email", "to_email": to_email}

    settings = get_settings()
    factory = get_session_factory(settings)
    report_uuid = UUID(report_id)
    org_uuid = UUID(org_id)

    service = ReportService()
    email_client = get_email_client()

    download_url = ""
    async with factory() as session:
        await set_org_context(session, org_uuid)
        payload = await service.build_email_payload(session, org_uuid, report_uuid)
        if payload is None:
            msg = f"Report {report_id} not found for email send"
            raise ValueError(msg)
        subject, html_body, pdf_bytes, filename = payload
        report_row = await service.get_report(session, org_uuid, report_uuid)
        if report_row is not None:
            download_url = report_row[1]

    result = await email_client.send_report(
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        pdf_bytes=pdf_bytes,
        filename=filename,
        download_url=download_url or None,
    )
    logger.info(
        "send_report_email_task completed",
        extra={
            "report_id": report_id,
            "org_id": org_id,
            "to_email": to_email,
            "provider": result.provider,
        },
    )
    return {"status": "ok", "provider": result.provider, "to_email": to_email}
