"""Optional LangSmith / Sentry / OpenTelemetry init and run-level cost logging."""

from __future__ import annotations

import json
import logging
import os
import sys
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
_otel_tracer: Any = None


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        from quorum.infra.request_context import get_org_id, get_request_id

        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = get_request_id()
        if request_id:
            payload["request_id"] = request_id
        org_id = get_org_id()
        if org_id:
            payload["org_id"] = org_id
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_structured_logging(*, json_logs: bool = False, log_level: str = "INFO") -> None:
    """Configure root logging — JSON lines in production, plain text in dev."""
    root = logging.getLogger()
    if root.handlers:
        return

    handler = logging.StreamHandler(sys.stdout)
    if json_logs:
        handler.setFormatter(_JsonLogFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"),
        )

    root.addHandler(handler)
    root.setLevel(getattr(logging, log_level.upper(), logging.INFO))


def init_telemetry(settings: Settings) -> None:
    """Initialize optional observability providers (idempotent)."""
    global _initialized, _langsmith_client, _otel_tracer
    if _initialized:
        return

    configure_structured_logging(
        json_logs=settings.log_json,
        log_level="DEBUG" if settings.debug else "INFO",
    )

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

    if settings.otel_enabled:
        _otel_tracer = _init_opentelemetry(settings)

    _initialized = True


def _init_opentelemetry(settings: Settings) -> Any:
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning("OTEL_ENABLED set but opentelemetry packages are not installed — skipping")
        return None

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "deployment.environment": settings.sentry_environment,
        },
    )
    provider = TracerProvider(resource=resource)

    if settings.otel_exporter_otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            logger.info(
                "OpenTelemetry OTLP exporter configured endpoint=%s",
                settings.otel_exporter_otlp_endpoint,
            )
        except ImportError:
            logger.warning(
                "OTEL_EXPORTER_OTLP_ENDPOINT set but OTLP exporter is not installed — "
                "traces will not be exported",
            )

    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer(settings.otel_service_name)
    logger.info("OpenTelemetry tracing enabled service=%s", settings.otel_service_name)
    return tracer


def get_tracer() -> Any:
    return _otel_tracer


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


def log_http_request(
    *,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
) -> None:
    """Structured access log for every HTTP request."""
    logger.info(
        "http_request method=%s path=%s status=%s duration_ms=%.2f",
        method,
        path,
        status_code,
        duration_ms,
    )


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
