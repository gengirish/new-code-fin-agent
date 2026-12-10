import os

from arq.connections import RedisSettings
from arq.cron import cron
from arq.worker import func

from quorum.config import get_settings
from quorum.infra.production import validate_production_settings
from quorum.infra.telemetry import init_telemetry, shutdown_telemetry
from quorum.workers.autopilot_tasks import (
    AUTO_APPROVE_JOB_TIMEOUT,
    autopilot_auto_approve_task,
)
from quorum.workers.tasks import (
    generate_lesson_task,
    health_check_task,
    ingest_ticker_task,
    measure_outcomes_task,
    process_document_task,
    run_analysis_task,
    schedule_due_outcome_measurements_task,
    send_report_email_task,
    watchlist_autopilot_task,
    watchlist_item_reanalyze_task,
)
from quorum.workers.track_record_tasks import (
    TRACK_RECORD_JOB_TIMEOUT,
    track_record_score_task,
    track_record_weekly_task,
)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")

# Arq's default job_timeout is 300s, which the analysis graph outgrew: it makes ~15
# sequential LLM calls (4 analysts → credibility → bull/bear rounds → trader → 3 risk
# agents → contradiction → PM) and runs were being killed mid-graph. Scoped to the two
# graph-running tasks so short jobs keep failing fast on the 300s default.
ANALYSIS_JOB_TIMEOUT = 1800
# Re-analyze does ingestion + a full in-process run_analysis_task + alerting.
REANALYZE_JOB_TIMEOUT = 2100


async def worker_startup(_ctx: dict) -> None:
    settings = get_settings()
    validate_production_settings(settings, role="worker")
    # Analyses execute here, not in the API — tracing and error reporting must be
    # initialised in this process or no run is ever traced.
    init_telemetry(settings)


async def worker_shutdown(_ctx: dict) -> None:
    shutdown_telemetry()


class WorkerSettings:
    """Arq worker configuration — run via `arq quorum.workers.settings.WorkerSettings`."""

    functions = [
        health_check_task,
        ingest_ticker_task,
        process_document_task,
        func(run_analysis_task, timeout=ANALYSIS_JOB_TIMEOUT),
        measure_outcomes_task,
        generate_lesson_task,
        send_report_email_task,
        func(watchlist_item_reanalyze_task, timeout=REANALYZE_JOB_TIMEOUT),
        watchlist_autopilot_task,
        schedule_due_outcome_measurements_task,
        func(track_record_weekly_task, timeout=TRACK_RECORD_JOB_TIMEOUT),
        track_record_score_task,
        func(autopilot_auto_approve_task, timeout=AUTO_APPROVE_JOB_TIMEOUT),
    ]

    # Arq in-process cron (worker must stay running). Alternatives: Fly Machines
    # scheduled run or external cron hitting /api/v1/internal/cron/* with X-Cron-Secret.
    cron_jobs = [
        cron(watchlist_autopilot_task, hour=2, minute=0),
        # QA D9 (a): hourly, at :15, so it never coincides with the 02:00 autopilot start.
        cron(
            autopilot_auto_approve_task,
            minute=15,
            timeout=AUTO_APPROVE_JOB_TIMEOUT,
        ),
        cron(schedule_due_outcome_measurements_task, hour=3, minute=0),
        # Forward track record: weekly slice (Mon 04:00 UTC), nightly scoring snapshot.
        cron(
            track_record_weekly_task,
            weekday="mon",
            hour=4,
            minute=0,
            timeout=TRACK_RECORD_JOB_TIMEOUT,
        ),
        cron(track_record_score_task, hour=5, minute=0),
    ]

    on_startup = worker_startup
    on_shutdown = worker_shutdown
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
