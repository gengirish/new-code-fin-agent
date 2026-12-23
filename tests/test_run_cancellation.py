"""A run cancelled by the Arq job timeout must report itself as failed.

Arq enforces `job_timeout` by cancelling the task coroutine. CancelledError is a
BaseException, so `except Exception` never sees it — before this handler existed,
a timed-out run was abandoned at 'pending' with no error_message, and the war room
could not tell it apart from a run still in progress.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from quorum.workers import tasks

pytestmark = pytest.mark.unit


class _FakeSession:
    def __init__(self, recorder: dict) -> None:
        self._recorder = recorder

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    async def commit(self) -> None:
        self._recorder["committed"] = self._recorder.get("committed", 0) + 1

    async def rollback(self) -> None:
        self._recorder["rolled_back"] = True


class _FakeRunRepo:
    def __init__(self, recorder: dict) -> None:
        self._recorder = recorder

    async def update_status(
        self,
        _session: object,
        run_uuid: object,
        *,
        org_id: object,
        status: str,
        error_message: str,
    ) -> None:
        self._recorder["org_id"] = org_id
        self._recorder["status"] = status
        self._recorder["error_message"] = error_message
        self._recorder["run_uuid"] = run_uuid


class _FakeAnalysisService:
    def __init__(self, recorder: dict) -> None:
        self._run_repo = _FakeRunRepo(recorder)

    async def get_run(self, _session: object, _org: object, _run: object) -> object:
        return SimpleNamespace(status="pending", config={})

    # The real method, so the terminal-status check under test is production's own.
    fail_run_if_active = tasks.AnalysisService.fail_run_if_active


@pytest.fixture
def cancel_env(monkeypatch: pytest.MonkeyPatch) -> dict:
    recorder: dict = {}
    monkeypatch.setattr(tasks, "set_org_context", _noop_async)
    monkeypatch.setattr(tasks, "get_redis", lambda _s: object())
    monkeypatch.setattr(tasks, "publish_run_event", _record_event(recorder))
    return recorder


async def _noop_async(*_args: object, **_kwargs: object) -> None:
    return None


def _record_event(recorder: dict):
    async def _publish(_client: object, run_id: str, payload: dict) -> None:
        recorder["event"] = (run_id, payload)

    return _publish


@pytest.mark.asyncio
async def test_cancelled_run_is_marked_failed(cancel_env: dict) -> None:
    recorder = cancel_env
    org_uuid, run_uuid = uuid4(), uuid4()
    service = _FakeAnalysisService(recorder)

    await tasks._fail_run_after_cancel(
        lambda: _FakeSession(recorder),
        service,
        object(),
        org_uuid,
        run_uuid,
        str(run_uuid),
        "Run cancelled by the worker (job timeout or shutdown)",
    )

    assert recorder["status"] == "failed"
    assert "cancelled" in recorder["error_message"]
    assert recorder["run_uuid"] == run_uuid
    assert recorder["org_id"] == org_uuid
    assert recorder["committed"] == 1
    assert recorder["event"][1]["type"] == "run_failed"


@pytest.mark.asyncio
async def test_finished_run_is_not_overwritten(
    cancel_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that completed just before the cancellation landed keeps its status."""
    recorder = cancel_env
    service = _FakeAnalysisService(recorder)

    async def _completed(*_a: object, **_k: object) -> object:
        return SimpleNamespace(status="completed")

    monkeypatch.setattr(service, "get_run", _completed)

    await tasks._fail_run_after_cancel(
        lambda: _FakeSession(recorder),
        service,
        object(),
        uuid4(),
        uuid4(),
        "run-1",
        "Run cancelled by the worker (job timeout or shutdown)",
    )

    assert "status" not in recorder


@pytest.mark.asyncio
async def test_db_failure_during_teardown_is_swallowed(cancel_env: dict) -> None:
    """Cleanup runs during teardown — it must never raise over the cancellation."""

    def _explode() -> None:
        raise RuntimeError("connection already closed")

    await tasks._fail_run_after_cancel(
        _explode,
        _FakeAnalysisService(cancel_env),
        object(),
        uuid4(),
        uuid4(),
        "run-1",
        "msg",
    )
    assert "event" not in cancel_env


@pytest.mark.asyncio
async def test_timeout_cancel_marks_the_run_failed_end_to_end(
    monkeypatch: pytest.MonkeyPatch, cancel_env: dict
) -> None:
    """Cancel run_analysis_task mid-graph, as Arq's job_timeout does, and check the row."""
    recorder = cancel_env
    entered = asyncio.Event()

    class _HangingService(_FakeAnalysisService):
        async def execute_run(self, *_a: object, **_k: object) -> None:
            entered.set()
            await asyncio.sleep(3600)

    service = _HangingService(recorder)

    class _Ingestion:
        def __init__(self, **_k: object) -> None:
            pass

        async def ingest_ticker(self, *_a: object, **_k: object) -> SimpleNamespace:
            # Like IngestionRun: the worker hands ``stats`` to execute_run.
            return SimpleNamespace(stats={})

    monkeypatch.setattr(tasks, "get_settings", lambda: object())
    monkeypatch.setattr(tasks, "get_session_factory", lambda _s: lambda: _FakeSession(recorder))
    monkeypatch.setattr(tasks, "_build_orchestrator", lambda: object())
    monkeypatch.setattr(tasks, "IngestionService", _Ingestion)
    monkeypatch.setattr(tasks, "AnalysisService", lambda **_k: service)
    monkeypatch.setattr(tasks, "_maybe_auto_resume_stub", _noop_async)

    task = asyncio.create_task(tasks.run_analysis_task({}, str(uuid4()), str(uuid4()), "MSFT"))
    await asyncio.wait_for(entered.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The cancellation still propagates, but the run no longer sits at 'pending'.
    assert recorder["status"] == "failed"
    assert "cancelled" in recorder["error_message"]
    assert recorder["event"][1]["type"] == "run_failed"
