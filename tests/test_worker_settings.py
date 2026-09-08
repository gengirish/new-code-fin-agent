"""Unit tests for Arq worker registration and job timeouts."""

from __future__ import annotations

import pytest
from arq.worker import Function
from quorum.workers.settings import (
    ANALYSIS_JOB_TIMEOUT,
    REANALYZE_JOB_TIMEOUT,
    WorkerSettings,
)

pytestmark = pytest.mark.unit


def _registered() -> dict[str, Function | object]:
    """Map registered job name → entry, matching how Arq resolves enqueued jobs."""
    out: dict[str, Function | object] = {}
    for entry in WorkerSettings.functions:
        name = entry.name if isinstance(entry, Function) else entry.__qualname__
        out[name] = entry
    return out


@pytest.mark.parametrize(
    ("job_name", "expected"),
    [
        ("run_analysis_task", ANALYSIS_JOB_TIMEOUT),
        ("watchlist_item_reanalyze_task", REANALYZE_JOB_TIMEOUT),
    ],
)
def test_graph_tasks_outrank_the_default_job_timeout(job_name: str, expected: int) -> None:
    """Arq's 300s default killed analysis runs mid-graph — these two need longer."""
    entry = _registered()[job_name]
    assert isinstance(entry, Function)
    assert entry.timeout_s == expected
    assert expected > 300


def test_registered_names_match_enqueue_call_sites() -> None:
    """Wrapping a task in func() must not change the name producers enqueue by."""
    names = set(_registered())
    assert {
        "run_analysis_task",
        "watchlist_item_reanalyze_task",
        "ingest_ticker_task",
        "send_report_email_task",
        "measure_outcomes_task",
        "watchlist_autopilot_task",
    } <= names


def test_short_jobs_keep_the_fast_default() -> None:
    """Only the graph-running tasks get a long leash; the rest should fail fast."""
    for job_name in ("health_check_task", "ingest_ticker_task", "send_report_email_task"):
        entry = _registered()[job_name]
        assert not isinstance(entry, Function), f"{job_name} should use the default timeout"
