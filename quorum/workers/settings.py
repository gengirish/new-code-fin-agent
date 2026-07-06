import os

from arq.connections import RedisSettings

from quorum.workers.tasks import (
    generate_lesson_task,
    health_check_task,
    ingest_ticker_task,
    measure_outcomes_task,
    run_analysis_task,
    watchlist_autopilot_task,
    watchlist_item_reanalyze_task,
)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


class WorkerSettings:
    """Arq worker configuration — run via `arq quorum.workers.settings.WorkerSettings`."""

    functions = [
        health_check_task,
        ingest_ticker_task,
        run_analysis_task,
        measure_outcomes_task,
        generate_lesson_task,
        watchlist_item_reanalyze_task,
        watchlist_autopilot_task,
    ]

    # watchlist_autopilot_task scheduling — Fly has no [processes] cron; pick one:
    #
    # 1. Arq in-process cron (uncomment below; worker must stay running):
    #    from arq.cron import cron
    #    cron_jobs = [cron(watchlist_autopilot_task, hour=2, minute=0)]
    #
    # 2. Fly Machines scheduled run (daily 02:00 UTC example):
    #    fly machine run -a quorum-worker --schedule "0 2 * * *" --command "<one-shot script>"
    #
    # 3. External cron hitting API internal endpoint:
    #    curl -X POST https://<api>/api/v1/internal/cron/watchlist-autopilot \
    #      -H "X-Cron-Secret: $CRON_SECRET"

    redis_settings = RedisSettings.from_dsn(REDIS_URL)
