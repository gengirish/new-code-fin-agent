"""D10: live sources decline instead of fabricating, and a bare NSE symbol fails clearly.

The TATASTEEL war room debated "$441.00" and "$491 billion": Yahoo had no bare
``TATASTEEL`` quote, so the adapter returned a synthetic one labelled USD. These
tests pin the replacement contract: in live mode a source returns real data or
declines with a reason; a missing listing fails the run with "did you mean".
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from quorum.domain.data_quality import (
    derive_run_mode,
    market_data_missing,
    no_market_data_message,
    summarize_source_declines,
)
from quorum.domain.errors import InvalidInputError
from quorum.domain.models import AnalysisRun
from quorum.ingestion import orchestrator as orch_mod
from quorum.ingestion.base import NoMarketDataError, Source, SourceResult
from quorum.ingestion.orchestrator import (
    IngestionOrchestratorResult,
    ResilientIngestionOrchestrator,
    SourceFetchOutcome,
)
from quorum.ingestion.yahoo import YahooFinanceSource, suggest_listings
from quorum.services.analysis_service import AnalysisService
from quorum.services.ingestion_service import IngestionService, _attach_suggestions

_SUGGESTED = [
    {"symbol": "TATASTEEL.NS", "exchange": "NSE", "name": "TATA STEEL LIMITED"},
    {"symbol": "TATASTEEL.BO", "exchange": "Bombay", "name": "TATA STEEL LTD."},
]


def _stats(**sources: dict[str, Any]) -> dict[str, Any]:
    return {"sources": sources}


# --- domain: declines and run mode -------------------------------------------


def test_no_data_declines_are_honest_gaps_and_keep_the_run_live() -> None:
    stats = _stats(
        yahoo_finance={"items": 6, "error": None},
        sec_edgar={"items": 0, "error": "no data for 'TATASTEEL.NS'", "no_data": True},
        social={"items": 0, "error": "no data: no social posts", "no_data": True},
        transcripts={"items": 0, "error": "vendor_not_configured", "not_configured": True},
    )
    declines = summarize_source_declines(stats)
    assert set(declines) == {"sec_edgar", "social"}  # not_configured is not a decline
    assert {d["reason"] for d in declines.values()} == {"no_data"}
    quality = {"stub_evidence_count": 0, "declined_sources": declines}
    assert derive_run_mode(llm_stub=False, data_quality=quality) == "live"


def test_an_unreachable_source_degrades_the_run() -> None:
    stats = _stats(news={"items": 0, "error": "network down", "no_data": False})
    declines = summarize_source_declines(stats)
    assert declines == {"news": {"reason": "unavailable", "detail": "network down"}}
    quality = {"stub_evidence_count": 0, "declined_sources": declines}
    assert derive_run_mode(llm_stub=False, data_quality=quality) == "degraded"
    # Stub switches still win.
    assert derive_run_mode(llm_stub=True, data_quality=quality) == "stub"


def test_market_data_missing_only_for_a_no_data_market_source() -> None:
    assert market_data_missing(_stats(yahoo_finance={"items": 0, "error": "x", "no_data": True}))
    assert not market_data_missing(_stats(yahoo_finance={"items": 0, "error": "network down"}))
    assert not market_data_missing(_stats(yahoo_finance={"items": 3, "error": None}))
    assert not market_data_missing(None)


def test_no_market_data_message_offers_the_exchange_listings() -> None:
    stats = _stats(yahoo_finance={"no_data": True, "suggestions": _SUGGESTED})
    assert no_market_data_message("TATASTEEL", stats) == (
        "No market data for TATASTEEL. Did you mean TATASTEEL.NS (NSE) or TATASTEEL.BO (Bombay)?"
    )


def test_no_market_data_message_without_suggestions_explains_the_suffix() -> None:
    message = no_market_data_message("TATASTEEL", _stats(yahoo_finance={"no_data": True}))
    assert message.startswith("No market data for TATASTEEL.")
    assert ".NS" in message and ".BO" in message


# --- Yahoo: no fabricated quote, no assumed currency, listing search ----------


class _Resp:
    def __init__(self, status_code: int = 200, json_data: Any = None) -> None:
        self.status_code = status_code
        self._json = json_data or {}

    def json(self) -> Any:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://example.test")
            raise httpx.HTTPStatusError(
                "err", request=request, response=httpx.Response(self.status_code)
            )


@pytest.mark.asyncio
async def test_yahoo_bare_nse_symbol_raises_no_market_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(
        side_effect=[
            _Resp(json_data={"quoteResponse": {"result": []}}),
            _Resp(json_data={"chart": {"result": None}}),
        ]
    )
    with pytest.raises(NoMarketDataError):
        await YahooFinanceSource(client=client).fetch("TATASTEEL")


@pytest.mark.asyncio
async def test_yahoo_chart_404_for_an_unlisted_symbol_is_no_data_not_a_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live Yahoo: v7 quote answers 401, chart answers 404 for bare ``TATASTEEL``."""
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(
        side_effect=[
            _Resp(status_code=401),
            _Resp(status_code=404, json_data={"chart": {"result": None}}),
        ]
    )
    with pytest.raises(NoMarketDataError, match="404"):
        await YahooFinanceSource(client=client).fetch("TATASTEEL")


def test_ampersand_nse_symbols_are_vendor_safe() -> None:
    from quorum.ingestion.base import normalize_ticker

    assert normalize_ticker("m&m.ns") == "M&M.NS"


def test_yahoo_quote_without_currency_does_not_claim_usd() -> None:
    items = YahooFinanceSource()._normalize_quote("X.NS", {"regularMarketPrice": 10})
    assert "USD" not in items[0].content
    assert "currency not reported" in items[0].content
    assert items[0].metadata["currency"] is None


def test_yahoo_inr_quote_labels_price_and_market_cap() -> None:
    quote = {"regularMarketPrice": 152.3, "marketCap": 1_900_000_000_000, "currency": "INR"}
    content = YahooFinanceSource()._normalize_quote("TATASTEEL.NS", quote)[0].content
    assert "last price 152.3 INR" in content
    assert "market cap 1,900,000,000,000 INR" in content


@pytest.mark.asyncio
async def test_suggest_listings_keeps_same_symbol_equities_only() -> None:
    payload = {
        "quotes": [
            {"symbol": "TATASTEEL.NS", "quoteType": "EQUITY", "exchDisp": "NSE", "shortname": "T"},
            {"symbol": "TATASTEEL.BO", "quoteType": "EQUITY", "exchDisp": "Bombay"},
            {"symbol": "TATAMOTORS.NS", "quoteType": "EQUITY", "exchDisp": "NSE"},
            {"symbol": "TATASTEEL", "quoteType": "EQUITY"},  # the symbol that failed
            {"symbol": "TATASTEEL.NS-F", "quoteType": "FUTURE"},
        ]
    }
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(return_value=_Resp(json_data=payload))
    found = await suggest_listings("TATASTEEL", client=client)
    assert [s["symbol"] for s in found] == ["TATASTEEL.NS", "TATASTEEL.BO"]
    assert found[0]["exchange"] == "NSE"


@pytest.mark.asyncio
async def test_suggest_listings_failure_is_an_empty_hint() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get = AsyncMock(side_effect=httpx.ConnectError("down"))
    assert await suggest_listings("TATASTEEL", client=client) == []


# --- orchestrator + ingestion service ----------------------------------------


class _EmptyNews(Source):
    source_type = "news"

    async def fetch(self, ticker: str, *, since: datetime | None = None) -> SourceResult:
        raise NoMarketDataError(ticker, ticker, "no usable headlines", vendor_cost_usd=0.012)


@pytest.mark.asyncio
async def test_orchestrator_marks_no_data_and_keeps_vendor_spend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_cached = AsyncMock()
    monkeypatch.setattr(orch_mod, "get_cached", AsyncMock(return_value=None))
    monkeypatch.setattr(orch_mod, "set_cached", set_cached)
    monkeypatch.setattr(orch_mod, "acquire", AsyncMock(return_value=True))
    orch = ResilientIngestionOrchestrator(
        sources={"news": _EmptyNews()}, settings=SimpleNamespace()
    )

    outcome = (await orch.fetch_ticker("AAPL", ["news"])).by_source["news"]

    assert outcome.no_data is True
    assert outcome.items == []
    assert outcome.attempts == 1  # an empty answer is not retried
    assert outcome.vendor_cost_usd == pytest.approx(0.012)
    set_cached.assert_not_awaited()  # a decline is never cached as data


def _result(**outcomes: SourceFetchOutcome) -> IngestionOrchestratorResult:
    return IngestionOrchestratorResult(ticker="TATASTEEL", by_source=outcomes)


@pytest.mark.asyncio
async def test_listing_search_runs_only_when_the_market_source_has_no_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    search = AsyncMock(return_value=_SUGGESTED)
    service = IngestionService(
        orchestrator=ResilientIngestionOrchestrator(sources={}), listing_search=search
    )
    no_data = SourceFetchOutcome(source_type="yahoo_finance", error="no data", no_data=True)
    failed = SourceFetchOutcome(source_type="yahoo_finance", error="network down")

    assert await service._listing_suggestions("TATASTEEL", _result(yahoo_finance=failed)) == []
    search.assert_not_awaited()
    found = await service._listing_suggestions("TATASTEEL", _result(yahoo_finance=no_data))
    assert found == _SUGGESTED

    stats = {"sources": {"yahoo_finance": {"items": 0, "no_data": True}}}
    _attach_suggestions(stats, found)
    assert stats["sources"]["yahoo_finance"]["suggestions"] == _SUGGESTED


@pytest.mark.asyncio
async def test_listing_search_errors_never_fail_the_ingest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    service = IngestionService(
        orchestrator=ResilientIngestionOrchestrator(sources={}),
        listing_search=AsyncMock(side_effect=RuntimeError("boom")),
    )
    no_data = SourceFetchOutcome(source_type="yahoo_finance", error="no data", no_data=True)
    assert await service._listing_suggestions("TATASTEEL", _result(yahoo_finance=no_data)) == []


# --- analysis service ---------------------------------------------------------


def _service() -> tuple[AnalysisService, AnalysisRun]:
    service = AnalysisService()
    run = AnalysisRun(
        id=uuid4(),
        org_id=uuid4(),
        ticker_symbol="TATASTEEL",
        status="pending",
        mode="live",
        prompt_version="v1",
        config={},
    )
    service._run_repo.get_by_id = AsyncMock(return_value=run)
    service._run_repo.update_status = AsyncMock(return_value=run)
    service._run_repo.set_data_quality = AsyncMock()
    service._evidence_repo.list_for_ticker = AsyncMock(return_value=[])
    service._memory_service.retrieve_relevant_lessons = AsyncMock(return_value=[])
    service._get_redis = lambda: None
    service._stream_graph = AsyncMock(side_effect=RuntimeError("graph must not run"))
    return service, run


@pytest.mark.asyncio
async def test_run_with_no_market_data_fails_with_did_you_mean_before_the_graph() -> None:
    service, run = _service()
    stats = _stats(
        yahoo_finance={"items": 0, "error": "x", "no_data": True, "suggestions": _SUGGESTED}
    )

    with pytest.raises(InvalidInputError, match=r"Did you mean TATASTEEL\.NS \(NSE\)"):
        await service.execute_run(AsyncMock(), run.org_id, run.id, ingestion_stats=stats)

    service._stream_graph.assert_not_awaited()
    service._evidence_repo.list_for_ticker.assert_not_awaited()
    failed = service._run_repo.update_status.await_args_list[-1]
    assert failed.kwargs["status"] == "failed"
    assert "TATASTEEL.BO (Bombay)" in failed.kwargs["error_message"]


@pytest.mark.asyncio
async def test_unreachable_source_is_recorded_and_degrades_the_run() -> None:
    service, run = _service()
    stats = _stats(
        yahoo_finance={"items": 6, "error": None},
        news={"items": 0, "error": "network down"},
    )
    with (
        patch(
            "quorum.services.analysis_service.get_or_init_compiled_graph",
            AsyncMock(return_value=MagicMock()),
        ),
        patch("quorum.services.analysis_service.stub_mode_enabled", return_value=False),
        patch("quorum.services.analysis_service.ingestion_stub_enabled", return_value=False),
        pytest.raises(RuntimeError, match="graph must not run"),
    ):
        await service.execute_run(AsyncMock(), run.org_id, run.id, ingestion_stats=stats)

    recorded = service._run_repo.set_data_quality.await_args
    assert recorded.kwargs["mode"] == "degraded"
    assert recorded.kwargs["data_quality"]["declined_sources"] == {
        "news": {"reason": "unavailable", "detail": "network down"}
    }
