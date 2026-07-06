"""Optional LangSmith / Sentry init and run-level cost logging."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from quorum.config import Settings

logger = logging.getLogger(__name__)

_initialized = False
_langsmith_client: Any = None
_active_run_tree: Any = None


def init_telemetry(settings: Settings) -> None:
    """Initialize optional observability providers (idempotent)."""
    global _initialized, _langsmith_client
    if _initialized:
        return

    if settings.langsmith_api_key and settings.langsmith_tracing:
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
        if settings.langsmith_project:
            os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
        try:
            from langsmith import Client

            _langsmith_client = Client()
            logger.info("LangSmith tracing enabled project=%s", settings.langsmith_project)
        except ImportError:
            logger.warning(
                "LANGSMITH_API_KEY set but langsmith is not installed — env tracing only",
            )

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


def _langsmith_enabled() -> bool:
    return os.environ.get("LANGCHAIN_TRACING_V2", "").lower() in {"1", "true", "yes"}


@contextmanager
def trace_analysis_run(run_id: str | UUID) -> Iterator[None]:
    """Context manager for analysis run tracing (LangSmith when configured)."""
    run_key = str(run_id)
    logger.debug("trace_analysis_run start run_id=%s", run_key)

    if not _langsmith_enabled():
        try:
            yield
        finally:
            logger.debug("trace_analysis_run end run_id=%s", run_key)
        return

    run_tree = None
    try:
        from langsmith.run_trees import RunTree

        project = os.environ.get("LANGCHAIN_PROJECT")
        run_tree = RunTree(
            name="quorum_analysis_run",
            run_type="chain",
            inputs={"run_id": run_key},
            project_name=project,
        )
        run_tree.post()
        _set_active_run_tree(run_tree)
        yield
        run_tree.end(outputs={"run_id": run_key})
    except ImportError:
        logger.debug("langsmith unavailable — trace_analysis_run noop run_id=%s", run_key)
        yield
    except Exception:
        if run_tree is not None:
            run_tree.end(error="analysis run failed")
        raise
    finally:
        if run_tree is not None:
            try:
                run_tree.patch()
            except Exception:
                logger.debug("LangSmith run_tree.patch failed run_id=%s", run_key)
        _set_active_run_tree(None)
        logger.debug("trace_analysis_run end run_id=%s", run_key)


def log_run_cost(
    run_id: str | UUID,
    cost_usd: float | None,
    tokens: int | None = None,
) -> None:
    """Record LLM usage cost for an analysis run."""
    run_key = str(run_id)
    token_count = tokens if tokens is not None else 0
    logger.info(
        "analysis_run_cost run_id=%s cost_usd=%s tokens=%s",
        run_key,
        cost_usd,
        token_count,
    )

    metadata = {
        "run_id": run_key,
        "cost_usd": cost_usd,
        "tokens": token_count,
    }
    _attach_langsmith_metadata(metadata)


def _set_active_run_tree(run_tree: Any) -> None:
    global _active_run_tree
    _active_run_tree = run_tree


def _attach_langsmith_metadata(metadata: dict[str, Any]) -> None:
    if not _langsmith_enabled():
        return

    try:
        if _active_run_tree is not None:
            _active_run_tree.add_metadata(metadata)
            return

        from langsmith.run_helpers import get_current_run_tree

        current = get_current_run_tree()
        if current is not None:
            current.add_metadata(metadata)
    except ImportError:
        return
    except Exception:
        logger.debug("LangSmith metadata attach failed run_id=%s", metadata.get("run_id"))
