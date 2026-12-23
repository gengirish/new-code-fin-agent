"""Optional Langfuse / Sentry / OpenTelemetry init and run-level cost logging."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from quorum.config import Settings

logger = logging.getLogger(__name__)

_initialized = False
_langfuse: Any = None
_langfuse_public_key: str | None = None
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
    global _initialized, _langfuse, _langfuse_public_key, _otel_tracer
    if _initialized:
        return

    configure_structured_logging(
        json_logs=settings.log_json,
        log_level="DEBUG" if settings.debug else "INFO",
    )

    if settings.langfuse_public_key and settings.langfuse_secret_key:
        _langfuse = _init_langfuse(settings)
        if _langfuse is not None:
            _langfuse_public_key = settings.langfuse_public_key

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


def _init_langfuse(settings: Settings) -> Any:
    try:
        from langfuse import Langfuse, LangfuseOtelSpanAttributes

        # Imported here, not only per run: the LangChain integration has its own
        # dependency (`langchain`), and a missing one must switch tracing off once at
        # startup — not raise inside every run, as it did in production.
        from langfuse.langchain import CallbackHandler  # noqa: F401
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
    except ImportError:
        logger.warning(
            "LANGFUSE_* keys set but langfuse or its LangChain integration is not "
            "installed — tracing off",
            exc_info=True,
        )
        return None

    environment = settings.app_env.strip().lower()
    rate = settings.langfuse_sample_rate
    # A private provider, not the global one. Left to itself Langfuse attaches to any
    # global provider, which would ship prompt and evidence text to Quorum's own OTLP
    # backend and Quorum's HTTP spans to Langfuse. Supplying the provider skips
    # Langfuse's setup, so it carries the environment and sampler that setup would add.
    provider = TracerProvider(
        resource=Resource.create({LangfuseOtelSpanAttributes.ENVIRONMENT: environment}),
        sampler=TraceIdRatioBased(rate) if rate < 1 else None,
    )
    try:
        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            base_url=settings.langfuse_base_url,
            environment=environment,
            tracer_provider=provider,
        )
    except Exception:
        logger.exception("Langfuse init failed — tracing off")
        return None

    logger.info(
        "Langfuse tracing enabled base_url=%s environment=%s sample_rate=%s",
        settings.langfuse_base_url,
        environment,
        rate,
    )
    return client


_SHUTDOWN_TIMEOUT_S = 10.0


def shutdown_telemetry(timeout_s: float = _SHUTDOWN_TIMEOUT_S) -> None:
    """Flush buffered traces and stop Langfuse. Safe to call more than once.

    The client is forgotten first. Langfuse keeps one resource manager per public key
    for the whole process, and its shutdown leaves a stop marker in the score queue
    that no thread will take out: a second shutdown of that client waits on
    ``Queue.join()`` forever. Every app lifespan after the first in one process (each
    TestClient in the test suite) hung there.

    The flush runs in a daemon thread bounded by ``timeout_s``, so an unreachable
    Langfuse cannot hold up an API or worker stop; traces not sent by then are lost.
    A later ``init_telemetry`` in the same process leaves tracing off.
    """
    global _langfuse, _langfuse_public_key
    client, _langfuse, _langfuse_public_key = _langfuse, None, None
    if client is None:
        return

    def _shutdown() -> None:
        try:
            client.shutdown()
        except Exception:
            logger.warning("Langfuse shutdown failed", exc_info=True)

    thread = threading.Thread(target=_shutdown, name="langfuse-shutdown", daemon=True)
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        logger.warning("Langfuse shutdown still running after %ss; traces may be lost", timeout_s)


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


@contextmanager
def trace_analysis_run(
    run_id: str | UUID,
    *,
    org_id: str | UUID | None = None,
    ticker: str | None = None,
    mode: str | None = None,
    name: str = "quorum_analysis_run",
) -> Iterator[list[Any]]:
    """Open one Langfuse trace for an analysis run and yield the graph callbacks.

    Pass the yielded list as ``callbacks`` in the LangGraph config: every node, and
    every LLM call inside a node, then nests under this trace. Yields ``[]`` when
    tracing is off or cannot start — tracing must never be the reason a run fails.
    """
    run_key = str(run_id)
    client = _langfuse
    if client is None:
        yield []
        return

    try:
        from langfuse import propagate_attributes
        from langfuse.langchain import CallbackHandler

        observation = client.start_as_current_observation(
            name=name,
            as_type="chain",
            input={"run_id": run_key, "ticker": ticker},
        )
        attributes = propagate_attributes(
            # The session groups a run with its post-review resume (a second trace);
            # the user is the tenant, so traces filter per organisation.
            session_id=run_key,
            user_id=str(org_id) if org_id is not None else None,
            tags=[tag for tag in (mode, ticker) if tag],
            metadata={"run_id": run_key},
            trace_name=name,
        )
        handler = CallbackHandler(public_key=_langfuse_public_key)
    except Exception:
        logger.warning("Langfuse trace setup failed run_id=%s — untraced", run_key, exc_info=True)
        yield []
        return

    with observation as span, attributes:
        try:
            yield [handler]
        except Exception as exc:
            span.update(level="ERROR", status_message=str(exc)[:1000])
            raise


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
    if _langfuse is None:
        return
    try:
        # Lands on the run's root observation: this is called from inside
        # trace_analysis_run, where that observation is the current span.
        _langfuse.update_current_span(metadata={"cost_usd": cost_usd, "tokens": token_count})
    except Exception:
        logger.debug("Langfuse cost metadata attach failed run_id=%s", run_key)


def record_run_output(run_id: str | UUID, output: dict[str, Any]) -> None:
    """Set the run trace's output — what Langfuse's trace list shows for the run.

    Carry the verdict only, never prompt or evidence text. Like log_run_cost, call
    from inside trace_analysis_run: Langfuse takes a trace's output from its root
    observation, which is the current span there.
    """
    if _langfuse is None:
        return
    try:
        _langfuse.update_current_span(output=output)
    except Exception:
        logger.debug("Langfuse output attach failed run_id=%s", run_id)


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
