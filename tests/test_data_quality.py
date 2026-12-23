"""Phase 0 stub visibility: run data quality, run mode, source labels, fallback counter."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from quorum.agents.state import EvidenceItem
from quorum.domain.data_quality import (
    derive_run_mode,
    stubbed_sources,
    summarize_evidence_quality,
)
from quorum.domain.models import AnalysisRun
from quorum.infra.db import set_org_context
from quorum.infra.fallback_metrics import count_degraded_runs_24h, record_degraded_run
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.services.analysis_service import AnalysisService
from quorum.services.data_source_backfill import (
    DataSourceBackfillService,
    _is_stub_embedding,
    _matches_stub_return,
)
from quorum.services.embedding_service import stub_embed
from quorum.services.memory_service import _stub_return
from quorum.services.report_service import _data_quality_banner
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_LIVE = {"stub": False}


def _evidence(source_type: str, *, stub: bool = False, reason: str | None = None) -> dict:
    meta: dict = {"stub": stub}
    if reason:
        meta["stub_reason"] = reason
    return {"source_type": source_type, "metadata": meta}


class TestSummarizeEvidenceQuality:
    def test_all_live_evidence(self) -> None:
        summary = summarize_evidence_quality(
            [_evidence("yahoo_finance"), _evidence("news"), _evidence("news")]
        )
        assert summary["evidence_count"] == 3
        assert summary["stub_evidence_count"] == 0
        assert summary["sources"]["news"] == {
            "items": 2,
            "stub_items": 0,
            "stub": False,
            "reasons": [],
        }

    def test_counts_stub_items_and_reasons_per_source(self) -> None:
        summary = summarize_evidence_quality(
            [
                _evidence("yahoo_finance"),
                _evidence("news", stub=True, reason="network_unavailable"),
                _evidence("news", stub=True, reason="no_headlines"),
                _evidence("news", stub=True, reason="no_headlines"),
                _evidence("social", stub=True),
            ]
        )
        assert summary["stub_evidence_count"] == 4
        assert summary["sources"]["news"]["stub_items"] == 3
        assert summary["sources"]["news"]["reasons"] == ["network_unavailable", "no_headlines"]
        assert summary["sources"]["social"]["reasons"] == ["unspecified"]
        assert summary["sources"]["yahoo_finance"]["stub"] is False
        assert stubbed_sources(summary) == ["news", "social"]

    def test_accepts_evidence_item_models(self) -> None:
        item = EvidenceItem(
            id="e1",
            source_type="sec_edgar",
            source_ref="sec:1",
            content="x",
            metadata={"stub": True, "stub_reason": "network_unavailable"},
        )
        summary = summarize_evidence_quality([item])
        assert summary["sources"]["sec_edgar"]["stub"] is True

    def test_empty_evidence(self) -> None:
        summary = summarize_evidence_quality([])
        assert summary == {"evidence_count": 0, "stub_evidence_count": 0, "sources": {}}
        assert stubbed_sources(None) == []


class TestDeriveRunMode:
    def test_live_when_no_stub_anywhere(self) -> None:
        dq = summarize_evidence_quality([_evidence("news")])
        assert derive_run_mode(llm_stub=False, data_quality=dq) == "live"

    def test_degraded_when_live_llm_but_stub_evidence(self) -> None:
        dq = summarize_evidence_quality([_evidence("news", stub=True)])
        assert derive_run_mode(llm_stub=False, data_quality=dq) == "degraded"

    def test_stub_when_llm_stub_even_with_stub_evidence(self) -> None:
        dq = summarize_evidence_quality([_evidence("news", stub=True)])
        assert derive_run_mode(llm_stub=True, data_quality=dq) == "stub"

    def test_stub_when_ingestion_stub_flag_set(self) -> None:
        assert derive_run_mode(llm_stub=False, ingestion_stub=True) == "stub"


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    async def expire(self, key: str, _seconds: int) -> bool:
        return True

    async def mget(self, keys: list[str]) -> list[str | None]:
        return [str(self.values[k]) if k in self.values else None for k in keys]


class _BrokenRedis:
    async def incr(self, key: str) -> int:
        raise ConnectionError("down")

    async def mget(self, keys: list[str]) -> list[str | None]:
        raise ConnectionError("down")


@pytest.mark.asyncio
class TestFallbackMetrics:
    async def test_counts_within_24h_window_only(self) -> None:
        client = _FakeRedis()
        now = datetime(2026, 9, 21, 12, tzinfo=UTC)
        await record_degraded_run(client, now=now)
        await record_degraded_run(client, now=now - timedelta(hours=5))
        await record_degraded_run(client, now=now - timedelta(hours=30))
        assert await count_degraded_runs_24h(client, now=now) == 2

    async def test_none_client_and_redis_errors_are_harmless(self) -> None:
        await record_degraded_run(None)
        await record_degraded_run(_BrokenRedis())  # type: ignore[arg-type]
        assert await count_degraded_runs_24h(None) is None
        assert await count_degraded_runs_24h(_BrokenRedis()) is None  # type: ignore[arg-type]


def _service_with_run_repo(run_repo: AsyncMock) -> AnalysisService:
    service = AnalysisService.__new__(AnalysisService)
    service._run_repo = run_repo
    return service


def _evidence_row(source_type: str, metadata: dict) -> SimpleNamespace:
    return SimpleNamespace(source_type=source_type, metadata_=metadata)


@pytest.mark.asyncio
class TestRecordDataQuality:
    async def test_live_llm_with_stub_evidence_marks_run_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("quorum.services.analysis_service.stub_mode_enabled", lambda: False)
        monkeypatch.setattr(
            "quorum.services.analysis_service.ingestion_stub_enabled", lambda: False
        )
        recorded = AsyncMock()
        monkeypatch.setattr("quorum.services.analysis_service.record_degraded_run", recorded)
        run_repo = AsyncMock()
        service = _service_with_run_repo(run_repo)
        run = SimpleNamespace(id=uuid4(), org_id=uuid4(), ticker_symbol="AAPL")

        mode = await service._record_data_quality(
            AsyncMock(),
            run,
            [
                _evidence_row("yahoo_finance", _LIVE),
                _evidence_row("news", {"stub": True, "stub_reason": "network_unavailable"}),
            ],
            redis_client=None,
        )

        assert mode == "degraded"
        kwargs = run_repo.set_data_quality.await_args.kwargs
        assert kwargs["org_id"] == run.org_id
        assert kwargs["mode"] == "degraded"
        assert kwargs["data_quality"]["llm"] == "live"
        assert kwargs["data_quality"]["stub_evidence_count"] == 1
        recorded.assert_awaited_once()

    async def test_live_evidence_keeps_run_live(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("quorum.services.analysis_service.stub_mode_enabled", lambda: False)
        monkeypatch.setattr(
            "quorum.services.analysis_service.ingestion_stub_enabled", lambda: False
        )
        recorded = AsyncMock()
        monkeypatch.setattr("quorum.services.analysis_service.record_degraded_run", recorded)
        run_repo = AsyncMock()
        service = _service_with_run_repo(run_repo)

        mode = await service._record_data_quality(
            AsyncMock(),
            SimpleNamespace(id=uuid4(), org_id=uuid4(), ticker_symbol="AAPL"),
            [_evidence_row("news", _LIVE)],
            redis_client=None,
        )

        assert mode == "live"
        recorded.assert_not_awaited()

    async def test_stub_llm_marks_run_stub(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("quorum.services.analysis_service.stub_mode_enabled", lambda: True)
        run_repo = AsyncMock()
        service = _service_with_run_repo(run_repo)

        mode = await service._record_data_quality(
            AsyncMock(),
            SimpleNamespace(id=uuid4(), org_id=uuid4(), ticker_symbol="AAPL"),
            [_evidence_row("news", {"stub": True})],
            redis_client=None,
        )

        assert mode == "stub"
        assert run_repo.set_data_quality.await_args.kwargs["data_quality"]["llm"] == "stub"


class TestReportBanner:
    def _run(self, mode: str, data_quality: dict | None = None) -> AnalysisRun:
        return AnalysisRun(
            id=uuid4(),
            org_id=uuid4(),
            ticker_symbol="AAPL",
            status="completed",
            mode=mode,
            data_quality=data_quality or {},
            prompt_version="v1",
            config={},
        )

    def test_live_run_has_no_banner(self) -> None:
        assert _data_quality_banner(self._run("live")) == ""

    def test_stub_run_is_labeled(self) -> None:
        assert "STUB RUN" in _data_quality_banner(self._run("stub"))

    def test_degraded_run_lists_stubbed_sources(self) -> None:
        dq = summarize_evidence_quality(
            [_evidence("news", stub=True), _evidence("social", stub=True), _evidence("sec_edgar")]
        )
        banner = _data_quality_banner(self._run("degraded", dq))
        assert "DEGRADED DATA" in banner
        assert "news, social" in banner
        assert "sec_edgar" not in banner

    def test_degraded_run_lists_unreachable_sources_without_claiming_synthetic(self) -> None:
        dq = {
            "stub_evidence_count": 0,
            "sources": {},
            "declined_sources": {
                "news": {"reason": "unavailable", "detail": "network down"},
                "sec_edgar": {"reason": "no_data", "detail": "no CIK"},
            },
        }
        banner = _data_quality_banner(self._run("degraded", dq))
        assert "unreachable" in banner and "news" in banner
        assert "sec_edgar" not in banner  # an honest "no data" is not degradation
        assert "Synthetic" not in banner


class TestBackfillClassification:
    def test_stub_return_is_recognized_exactly(self) -> None:
        stub = _stub_return("AAPL", "1m", kind="realized")
        assert _matches_stub_return(stub, "AAPL", "1m", "realized")
        assert not _matches_stub_return(stub + 0.001, "AAPL", "1m", "realized")
        assert not _matches_stub_return(0.0731, "AAPL", "1m", "realized")

    def test_stub_embedding_is_recognized_after_float32_storage(self) -> None:
        import numpy as np

        text = "Lesson for AAPL (buy): growth."
        stored = np.array(stub_embed(text), dtype=np.float32)
        assert _is_stub_embedding(stored, text)
        assert not _is_stub_embedding(np.array(stub_embed("other"), dtype=np.float32), text)


@pytest.mark.asyncio
async def test_backfill_org_labels_only_when_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("quorum.services.data_source_backfill.set_org_context", AsyncMock())
    stub_outcome = SimpleNamespace(
        horizon="1w",
        realized_return=_stub_return("AAPL", "1w", kind="realized"),
        benchmark_return=_stub_return("SPY", "1w", kind="benchmark"),
        benchmark_symbol="SPY",
    )
    real_outcome = SimpleNamespace(
        horizon="1m", realized_return=0.08, benchmark_return=0.03, benchmark_symbol="SPY"
    )
    stub_lesson = SimpleNamespace(text="stub lesson", embedding=stub_embed("stub lesson"))
    real_lesson = SimpleNamespace(text="real lesson", embedding=[0.5] * 1536)
    empty_lesson = SimpleNamespace(text="no vector", embedding=None)

    outcome_repo = AsyncMock()
    outcome_repo.list_unlabeled_with_ticker.return_value = [
        (stub_outcome, "AAPL"),
        (real_outcome, "AAPL"),
    ]
    lesson_repo = AsyncMock()
    lesson_repo.list_unlabeled.return_value = [stub_lesson, real_lesson, empty_lesson]
    service = DataSourceBackfillService(
        settings=SimpleNamespace(DEFAULT_BENCHMARK="SPY"),  # type: ignore[arg-type]
        outcome_repo=outcome_repo,
        lesson_repo=lesson_repo,
        org_repo=AsyncMock(),
    )

    counts = await service.backfill_org(AsyncMock(), uuid4(), apply=False)
    assert counts == {
        "outcomes_price_series": 1,
        "outcomes_stub": 1,
        "lessons_google": 1,
        "lessons_stub": 1,
        "lessons_no_embedding": 1,
    }
    outcome_repo.set_returns_source.assert_not_awaited()
    lesson_repo.set_embedding_source.assert_not_awaited()

    await service.backfill_org(AsyncMock(), uuid4(), apply=True)
    outcome_labels = [c.args[2] for c in outcome_repo.set_returns_source.await_args_list]
    lesson_labels = [c.args[2] for c in lesson_repo.set_embedding_source.await_args_list]
    assert outcome_labels == ["stub", "price_series"]
    assert lesson_labels == ["stub", "google"]


def test_run_response_exposes_data_quality() -> None:
    from quorum.api.v1.analysis import _run_response

    dq = summarize_evidence_quality([_evidence("news", stub=True)])
    run = SimpleNamespace(
        id=uuid4(),
        ticker_symbol="AAPL",
        status="completed",
        mode="degraded",
        conviction=0.6,
        cost_usd=None,
        error_message=None,
        started_at=datetime.now(UTC),
        completed_at=None,
        config={},
        data_quality=dq,
    )
    body = _run_response(run).model_dump()
    assert body["mode"] == "degraded"
    assert body["data_quality"]["sources"]["news"]["stub"] is True


@pytest.mark.integration
@pytest.mark.asyncio
async def test_set_data_quality_persists_under_rls(
    session_factory: async_sessionmaker[AsyncSession],
    org_a,
) -> None:
    repo = AnalysisRunRepository()
    dq = summarize_evidence_quality([_evidence("news", stub=True, reason="no_headlines")])
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = await repo.create(session, org_id=org_a.id, ticker_symbol="AAPL", config={})
        await repo.set_data_quality(
            session, run.id, data_quality=dq, mode="degraded", org_id=org_a.id
        )
        await session.commit()
        run_id = run.id

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        stored = await repo.get_by_id(session, run_id, org_id=org_a.id)
    assert stored is not None
    assert stored.mode == "degraded"
    assert stored.data_quality["sources"]["news"]["reasons"] == ["no_headlines"]
