import os

from arq.connections import RedisSettings
from arq.cron import cron

from quorum.config import get_settings
from quorum.infra.production import validate_production_settings
from quorum.workers.tasks import (
    generate_lesson_task,
    health_check_task,
    ingest_ticker_task,
    measure_outcomes_task,
    run_analysis_task,
    schedule_due_outcome_measurements_task,
    send_report_email_task,
    watchlist_autopilot_task,
    watchlist_item_reanalyze_task,
)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


async def worker_startup(_ctx: dict) -> None:
    validate_production_settings(get_settings(), role="worker")


class WorkerSettings:
    """Arq worker configuration — run via `arq quorum.workers.settings.WorkerSettings`."""

    functions = [
        health_check_task,
        ingest_ticker_task,
        run_analysis_task,
        measure_outcomes_task,
        generate_lesson_task,
        send_report_email_task,
        watchlist_item_reanalyze_task,
        watchlist_autopilot_task,
        schedule_due_outcome_measurements_task,
    ]

    # Arq in-process cron (worker must stay running). Alternatives: Fly Machines
    # scheduled run or external cron hitting /api/v1/internal/cron/* with X-Cron-Secret.
    cron_jobs = [
        cron(watchlist_autopilot_task, hour=2, minute=0),
        cron(schedule_due_outcome_measurements_task, hour=3, minute=0),
    ]

    on_startup = worker_startup
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
