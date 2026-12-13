"""QA D8: the frozen HITL interrupt summary is read from the checkpoint once."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from quorum.services import interrupt_cache
from quorum.services.analysis_service import AnalysisService


@pytest.fixture(autouse=True)
def _clean_cache():
    interrupt_cache.clear()
    yield
    interrupt_cache.clear()


def test_only_awaiting_review_is_cached() -> None:
    interrupt_cache.put("r1", "running", "s")
    assert interrupt_cache.get("r1", "running") is None
    interrupt_cache.put("r1", "awaiting_review", "s")
    assert interrupt_cache.get("r1", "awaiting_review") == "s"
    # A resumed run never sees the frozen summary, even before invalidation.
    assert interrupt_cache.get("r1", "running") is None
    interrupt_cache.invalidate("r1")
    assert interrupt_cache.get("r1", "awaiting_review") is None


def test_ttl_and_size_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(interrupt_cache.time, "monotonic", lambda: clock[0])
    interrupt_cache.put("r1", "awaiting_review", "s")
    clock[0] += interrupt_cache.TTL_SECONDS + 1
    assert interrupt_cache.get("r1", "awaiting_review") is None

    for i in range(interrupt_cache.MAX_ENTRIES + 5):
        interrupt_cache.put(f"r{i}", "awaiting_review", i)
    assert interrupt_cache.get("r0", "awaiting_review") is None
    assert interrupt_cache.get(f"r{interrupt_cache.MAX_ENTRIES + 4}", "awaiting_review") is not None


@pytest.mark.asyncio
async def test_second_interrupt_call_skips_the_checkpoint() -> None:
    org_id, run_id = uuid4(), uuid4()
    run = SimpleNamespace(org_id=org_id, status="awaiting_review", ticker_symbol="MSFT")
    service = AnalysisService(
        run_repo=SimpleNamespace(get_by_id=AsyncMock(return_value=run)),  # type: ignore[arg-type]
    )
    snapshot = SimpleNamespace(next=("portfolio_manager",), values={"ticker": "MSFT"})
    graph = SimpleNamespace(aget_state=AsyncMock(return_value=snapshot))
    with (
        patch("quorum.services.analysis_service.set_org_context", new=AsyncMock()),
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            new=AsyncMock(return_value=graph),
        ),
    ):
        first = await service.get_interrupt_state(AsyncMock(), org_id, run_id)
        second = await service.get_interrupt_state(AsyncMock(), org_id, run_id)
        # Another org never reaches the cache: the run lookup fails first.
        other = await service.get_interrupt_state(AsyncMock(), uuid4(), run_id)

    assert first is not None and second is first
    assert other is None
    assert graph.aget_state.await_count == 1
