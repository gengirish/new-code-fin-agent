"""Langfuse tracing: one trace per analysis run, with nodes and LLM calls nested in it.

Uses a real Langfuse client on a private tracer provider with an in-memory span
exporter, so the assertions are about the spans the SDK would actually ship.
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Iterator
from typing import Any, TypedDict
from uuid import uuid4

import pytest
from langfuse import Langfuse
from langfuse import LangfuseOtelSpanAttributes as Attr
from langgraph.graph import END, StateGraph
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from quorum.agents.llm_gateway import LLMGateway, build_messages
from quorum.config import Settings
from quorum.infra import telemetry

pytestmark = pytest.mark.unit

# Never contacted: spans go to the in-memory exporter, and nothing here scores or
# uploads media.
_UNREACHABLE = "http://127.0.0.1:9"


@pytest.fixture
def exporter(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    span_exporter = InMemorySpanExporter()
    public_key = f"pk-lf-test-{uuid4().hex[:8]}"
    client = Langfuse(
        public_key=public_key,
        secret_key="sk-lf-test",
        base_url=_UNREACHABLE,
        tracer_provider=TracerProvider(),
        span_exporter=span_exporter,
    )
    monkeypatch.setattr(telemetry, "_langfuse", client)
    monkeypatch.setattr(telemetry, "_langfuse_public_key", public_key)
    yield span_exporter
    client.shutdown()


def _flushed_spans(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    telemetry._langfuse.flush()
    return list(exporter.get_finished_spans())


def _metadata(span: ReadableSpan) -> str:
    """Observation metadata, however the SDK encodes it (one JSON value or flattened keys)."""
    return json.dumps(
        {
            k: v
            for k, v in (span.attributes or {}).items()
            if k.startswith(Attr.OBSERVATION_METADATA)
        }
    )


class _State(TypedDict, total=False):
    ticker: str
    summary: str


def _analyst_node(state: _State) -> dict[str, Any]:
    # Shaped like the real nodes: synchronous, calling the gateway with no config
    # argument — so the callbacks can only reach the LLM call through LangChain's
    # context propagation, which is exactly what production relies on.
    gateway = LLMGateway(stub=True)
    return {"summary": gateway.chat(build_messages("system", f"Analyse {state['ticker']}"))}


def _mini_graph() -> Any:
    builder = StateGraph(_State)
    builder.add_node("fundamentals_analyst", _analyst_node)
    builder.set_entry_point("fundamentals_analyst")
    builder.add_edge("fundamentals_analyst", END)
    return builder.compile()


def test_trace_yields_no_callbacks_when_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry, "_langfuse", None)

    with telemetry.trace_analysis_run("run-1") as callbacks:
        telemetry.log_run_cost("run-1", 0.05, tokens=120)
        telemetry.record_run_output("run-1", {"status": "completed"})

    assert callbacks == []


@pytest.mark.asyncio
async def test_node_and_llm_call_nest_under_the_run_trace(
    exporter: InMemorySpanExporter,
) -> None:
    run_id, org_id = uuid4(), uuid4()

    with telemetry.trace_analysis_run(
        run_id, org_id=org_id, ticker="AAPL", mode="stub"
    ) as callbacks:
        assert len(callbacks) == 1
        await _mini_graph().ainvoke({"ticker": "AAPL"}, config={"callbacks": callbacks})
        telemetry.log_run_cost(run_id, 0.0421, tokens=1234)
        telemetry.record_run_output(
            run_id, {"status": "completed", "rating": "BUY", "conviction": 0.72}
        )

    spans = _flushed_spans(exporter)
    by_id = {s.context.span_id: s for s in spans}
    root = next(s for s in spans if s.name == "quorum_analysis_run")

    assert {s.context.trace_id for s in spans} == {root.context.trace_id}

    generations = [s for s in spans if s.attributes.get(Attr.OBSERVATION_TYPE) == "generation"]
    assert generations, [(s.name, dict(s.attributes or {})) for s in spans]

    ancestry: list[str] = []
    span = generations[0]
    while span.parent is not None:
        span = by_id[span.parent.span_id]
        ancestry.append(span.name)
    assert "fundamentals_analyst" in ancestry
    assert ancestry[-1] == "quorum_analysis_run"

    # Trace-level attributes propagate to the observations opened inside the run.
    assert generations[0].attributes[Attr.TRACE_SESSION_ID] == str(run_id)
    assert generations[0].attributes[Attr.TRACE_USER_ID] == str(org_id)

    cost = _metadata(root)
    assert "0.0421" in cost and "1234" in cost

    # The verdict is the root observation's output, which Langfuse shows as the trace's.
    output = json.loads(root.attributes[Attr.OBSERVATION_OUTPUT])
    assert output == {"status": "completed", "rating": "BUY", "conviction": 0.72}


def test_failed_run_marks_the_trace_as_error(exporter: InMemorySpanExporter) -> None:
    with pytest.raises(RuntimeError), telemetry.trace_analysis_run("run-err"):
        raise RuntimeError("graph blew up")

    root = next(s for s in _flushed_spans(exporter) if s.name == "quorum_analysis_run")
    assert root.attributes.get(Attr.OBSERVATION_LEVEL) == "ERROR"
    assert "graph blew up" in str(root.attributes.get(Attr.OBSERVATION_STATUS_MESSAGE))


def test_trace_setup_failure_does_not_fail_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    class _BrokenClient:
        def start_as_current_observation(self, **_: Any) -> Any:
            raise RuntimeError("langfuse unreachable")

    monkeypatch.setattr(telemetry, "_langfuse", _BrokenClient())
    monkeypatch.setattr(telemetry, "_langfuse_public_key", "pk-lf-test")

    with telemetry.trace_analysis_run("run-x") as callbacks:
        pass

    assert callbacks == []


def test_init_keeps_langfuse_off_the_global_tracer_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(telemetry, "_initialized", False)
    monkeypatch.setattr(telemetry, "_langfuse", None)
    monkeypatch.setattr(telemetry, "_langfuse_public_key", None)
    global_provider = trace.get_tracer_provider()
    settings = Settings(
        langfuse_public_key=f"pk-lf-test-{uuid4().hex[:8]}",
        langfuse_secret_key="sk-lf-test",
        langfuse_base_url=_UNREACHABLE,
    )

    telemetry.init_telemetry(settings)
    try:
        assert telemetry._langfuse is not None
        assert telemetry._langfuse_public_key == settings.langfuse_public_key
        # Langfuse must not claim the global provider Quorum's own OTel export uses.
        assert trace.get_tracer_provider() is global_provider
    finally:
        telemetry.shutdown_telemetry()


def test_langchain_integration_is_importable() -> None:
    # Guards the declared dependencies, not the code: production shipped without
    # `langchain` and every run's trace setup raised. This only catches that in a
    # clean environment built from pyproject — CI installs the observability extra.
    from langfuse.langchain import CallbackHandler

    assert CallbackHandler is not None


def test_init_turns_tracing_off_when_the_langchain_integration_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "langfuse.langchain", None)  # import now fails
    settings = Settings(
        langfuse_public_key=f"pk-lf-test-{uuid4().hex[:8]}",
        langfuse_secret_key="sk-lf-test",
        langfuse_base_url=_UNREACHABLE,
    )

    assert telemetry._init_langfuse(settings) is None


def test_shutdown_twice_returns_instead_of_hanging(monkeypatch: pytest.MonkeyPatch) -> None:
    # Langfuse keeps one resource manager per public key, and its shutdown leaves a
    # stop marker in the score queue: a second flush of the same client never
    # returned. Every app lifespan after the first in one process hung there.
    public_key = f"pk-lf-test-{uuid4().hex[:8]}"
    client = Langfuse(
        public_key=public_key,
        secret_key="sk-lf-test",
        base_url=_UNREACHABLE,
        tracer_provider=TracerProvider(),
    )
    monkeypatch.setattr(telemetry, "_langfuse", client)
    monkeypatch.setattr(telemetry, "_langfuse_public_key", public_key)

    telemetry.shutdown_telemetry(timeout_s=5)
    assert telemetry._langfuse is None

    # A second app in the process: the singleton hands back the shut-down manager.
    monkeypatch.setattr(telemetry, "_langfuse", Langfuse(public_key=public_key))
    telemetry.shutdown_telemetry(timeout_s=1)
    telemetry.shutdown_telemetry(timeout_s=1)
    assert telemetry._langfuse is None


def test_shutdown_gives_up_after_the_timeout(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class _StuckClient:
        def shutdown(self) -> None:
            time.sleep(30)

    monkeypatch.setattr(telemetry, "_langfuse", _StuckClient())

    started = time.monotonic()
    with caplog.at_level("WARNING", logger=telemetry.__name__):
        telemetry.shutdown_telemetry(timeout_s=0.2)

    assert time.monotonic() - started < 5
    assert "traces may be lost" in caplog.text
    assert telemetry._langfuse is None
