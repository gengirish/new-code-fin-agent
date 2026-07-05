"""Optional LangSmith / Sentry init and run-level cost logging."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from quorum.config import Settings

logger = logging.getLogger(__name__)

_initialized = False


def init_telemetry(settings: Settings) -> None:
    """Initialize optional observability providers (idempotent)."""
    global _initialized
    if _initialized:
        return

    if settings.langsmith_api_key:
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
        if settings.langsmith_project:
            os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
        logger.info("LangSmith tracing enabled project=%s", settings.langsmith_project)

    if settings.sentry_dsn:
        try:
            import sentry_sdk

            sentry_sdk.init(
                dsn=settings.sentry_dsn,
                environment=settings.sentry_environment,
                traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
            )
            logger.info(
                "Sentry initialized environment=%s",
                settings.sentry_environment,
            )
        except ImportError:
            logger.warning("SENTRY_DSN set but sentry-sdk is not installed — skipping")

    _initialized = True


@contextmanager
def trace_analysis_run(run_id: str | UUID) -> Iterator[None]:
    """Context manager for analysis run tracing (LangSmith when configured)."""
    run_key = str(run_id)
    logger.debug("trace_analysis_run start run_id=%s", run_key)
    try:
        yield
    finally:
        logger.debug("trace_analysis_run end run_id=%s", run_key)


def log_run_cost(
    run_id: str | UUID,
    cost_usd: float | None,
    tokens: int | None = None,
) -> None:
    """Record LLM usage cost for an analysis run."""
    logger.info(
        "analysis_run_cost run_id=%s cost_usd=%s tokens=%s",
        run_id,
        cost_usd,
        tokens if tokens is not None else 0,
    )
