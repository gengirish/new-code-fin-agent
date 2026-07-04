import os

from arq.connections import RedisSettings

from quorum.workers.tasks import health_check_task, ingest_ticker_task, run_analysis_task

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


class WorkerSettings:
    """Arq worker configuration — run via `arq quorum.workers.settings.WorkerSettings`."""

    functions = [health_check_task, ingest_ticker_task, run_analysis_task]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
