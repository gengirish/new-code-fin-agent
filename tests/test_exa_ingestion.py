"""Exa news + transcripts ingestion — offline, driven by recorded-style fixtures."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from quorum.ingestion import cache as cache_mod
from quorum.ingestion import exa as exa_mod
from quorum.ingestion import orchestrator as orch_mod
from quorum.ingestion.base import (
    Source,
    SourceItem,
    SourceResult,
    VendorNotConfiguredError,
    utc_now,
)
from quorum.ingestion.exa import TranscriptsSource, is_company_transcript, search_window
from quorum.ingestion.news import NewsSource
from quorum.ingestion.news_providers import fetch_with_fallback
from quorum.ingestion.orchestrator import ResilientIngestionOrchestrator
from quorum.services.ingestion_service import IngestionService

pytestmark = pytest.mark.unit

_FIXTURES = Path(__file__).parent / "fixtures"
_EXA_NEWS = json.loads((_FIXTURES / "exa_news_search.json").read_text())
_EXA_TRANSCRIPTS = json.loads((_FIXTURES / "exa_transcripts_search.json").read_text())
# Live Exa responses recorded 2026-11-04, highlights trimmed.
_LIVE_FILINGS = json.loads((_FIXTURES / "exa_live_financial_report_filings.json").read_text())
_LIVE_TRANSCRIPTS = json.loads((_FIXTURES / "exa_live_call_transcripts.json").read_text())
_NEWSAPI_OK = {
    "status": "ok",
    "articles": [
        {
            "title": "Apple headline from NewsAPI",
            "description": "AAPL",
            "url": "https://www.reuters.com/markets/apple-newsapi",
            "publishedAt": "2024-06-14T12:00:00Z",
            "source": {"name": "Reuters"},
        }
    ],
}


class _Recorder:
    """httpx.MockTransport handler that records requests and routes by host."""

    def __init__(self, routes: dict[str, httpx.Response]) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        for host, response in self.routes.items():
            if host in str(request.url):
                return response
        return httpx.Response(503)

    def hosts(self) -> list[str]:
        return [r.url.host for r in self.requests]

    def exa_body(self) -> dict[str, Any]:
        exa = [r for r in self.requests if r.url.host == "api.exa.ai"]
        return json.loads(exa[-1].content)


def _client(recorder: _Recorder) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(recorder))


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.delenv("NEWS_API_KEY", raising=False)
    monkeypatch.delenv("NEWSDATA_API_KEY", raising=False)
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    monkeypatch.setattr(exa_mod, "get_settings", lambda: SimpleNamespace(exa_api_key=None))

    async def _allow(_bucket: str) -> bool:
        return True

    monkeypatch.setattr(exa_mod, "_default_rate_limiter", _allow)


@pytest.mark.asyncio
async def test_exa_is_first_provider_when_keyed() -> None:
    rec = _Recorder(
        {"api.exa.ai": httpx.Response(200, json=_EXA_NEWS), "newsapi.org": httpx.Response(500)}
    )
    async with _client(rec) as client:
        articles, provider = await fetch_with_fallback(
            client, "AAPL", news_api_key="n", newsdata_api_key=None, exa_api_key="exa-key"
        )
    assert provider == "exa"
    assert rec.hosts() == ["api.exa.ai"]
    assert rec.requests[0].headers["x-api-key"] == "exa-key"
    assert {a["source_provider"] for a in articles} == {"exa"}
    # Best-scored highlight first.
    assert articles[0]["highlights"][0].startswith("Shares of Apple Inc (AAPL) rose 2%")


@pytest.mark.asyncio
async def test_exa_skipped_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEWS_API_KEY", "n")
    rec = _Recorder({"newsapi.org": httpx.Response(200, json=_NEWSAPI_OK)})
    async with _client(rec) as client:
        result = await NewsSource(client=client).fetch("AAPL")
    assert "api.exa.ai" not in rec.hosts()
    assert result.items[0].metadata["source_provider"] == "newsapi"
    assert result.vendor_cost_usd == 0.0


@pytest.mark.asyncio
async def test_past_dated_as_of_bounds_exa_query_and_trims() -> None:
    rec = _Recorder({"api.exa.ai": httpx.Response(200, json=_EXA_NEWS)})
    async with _client(rec) as client:
        articles, provider = await fetch_with_fallback(
            client,
            "AAPL",
            news_api_key=None,
            newsdata_api_key=None,
            exa_api_key="k",
            as_of=date(2024, 6, 11),
            company_name="Apple Inc.",
            exa_domains=["reuters.com"],
        )
    body = rec.exa_body()
    assert body["endPublishedDate"] == "2024-06-11T23:59:59.999Z"
    assert body["startPublishedDate"] == "2024-05-28T00:00:00.000Z"
    assert body["category"] == "news"
    assert body["numResults"] == 10
    assert body["query"] == "Apple Inc. (AAPL) stock news"
    assert body["includeDomains"] == ["reuters.com"]
    assert set(body["contents"]["highlights"]) == {"query"}
    # The 2024-06-12 CNBC article is after as_of and must not survive.
    assert provider == "exa"
    assert [a["outlet"] for a in articles] == ["reuters.com"]


def test_search_window_prefers_since_and_live_has_no_end() -> None:
    since = datetime(2024, 6, 1, 8, 30, tzinfo=UTC)
    start, end = search_window(since=since, as_of=None, lookback_days=14)
    assert start == "2024-06-01T08:30:00.000Z"
    assert end is None


@pytest.mark.parametrize("status", [429, 401, 403])
@pytest.mark.asyncio
async def test_exa_throttle_or_auth_falls_back_to_newsapi(status: int) -> None:
    rec = _Recorder(
        {
            "api.exa.ai": httpx.Response(status, json={"error": "x"}),
            "newsapi.org": httpx.Response(200, json=_NEWSAPI_OK),
        }
    )
    spend: dict[str, float] = {}
    async with _client(rec) as client:
        articles, provider = await fetch_with_fallback(
            client, "AAPL", news_api_key="n", newsdata_api_key=None, exa_api_key="k", spend=spend
        )
    assert provider == "newsapi"
    assert rec.hosts() == ["api.exa.ai", "newsapi.org"]
    assert spend == {}


@pytest.mark.asyncio
async def test_exa_429_without_other_keys_falls_back_to_rss() -> None:
    rss = (
        '<?xml version="1.0"?><rss><channel><title>Yahoo Finance</title><item>'
        "<title>AAPL gains</title><link>https://finance.yahoo.com/n/1</link>"
        "<pubDate>Tue, 15 Jun 2024 12:00:00 +0000</pubDate></item></channel></rss>"
    )
    rec = _Recorder(
        {"api.exa.ai": httpx.Response(429), "finance.yahoo.com": httpx.Response(200, text=rss)}
    )
    async with _client(rec) as client:
        _articles, provider = await fetch_with_fallback(
            client, "AAPL", news_api_key=None, newsdata_api_key=None, exa_api_key="k"
        )
    assert provider == "rss"


@pytest.mark.asyncio
async def test_exa_cost_captured_on_items_and_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXA_API_KEY", "k")
    rec = _Recorder({"api.exa.ai": httpx.Response(200, json=_EXA_NEWS)})
    async with _client(rec) as client:
        result = await NewsSource(client=client).fetch(
            "AAPL", since=datetime(2024, 6, 1, tzinfo=UTC)
        )
    assert result.stub is False
    assert result.vendor_cost_usd == pytest.approx(0.009)
    item = result.items[0]
    assert item.source_ref.startswith("news:exa:AAPL:")
    assert item.span == "reuters.com · 2024-06-10T14:05:00Z"
    assert item.metadata["vendor_cost_usd"] == pytest.approx(0.0045)
    assert item.metadata["published_at"] == "2024-06-10T14:05:00Z"
    assert item.metadata["authority_score"] == pytest.approx(0.95)
    assert item.metadata["highlights"]


@pytest.mark.asyncio
async def test_ingestion_stats_aggregate_vendor_cost() -> None:
    from quorum.ingestion.orchestrator import IngestionOrchestratorResult, SourceFetchOutcome

    repo = AsyncMock()
    repo.bulk_insert_price_series.return_value = 0
    repo.bulk_insert_sec_filings.return_value = 0
    repo.bulk_insert_news.return_value = 0
    repo.bulk_insert_social.return_value = 0
    service = IngestionService(
        orchestrator=ResilientIngestionOrchestrator(sources={}),
        market_repo=repo,
        evidence_repo=AsyncMock(),
    )
    result = IngestionOrchestratorResult(
        ticker="AAPL",
        as_of=date(2024, 6, 11),
        by_source={
            "news": SourceFetchOutcome(source_type="news", vendor_cost_usd=0.009),
            "transcripts": SourceFetchOutcome(
                source_type="transcripts", error="vendor_not_configured"
            ),
        },
    )
    stats = await service._persist_result(
        AsyncMock(),
        org_id=uuid4(),
        run_id=uuid4(),
        ticker_id=uuid4(),
        ticker_symbol="AAPL",
        result=result,
    )
    assert stats["sources"]["news"]["vendor_cost_usd"] == pytest.approx(0.009)
    assert stats["vendor_cost_usd"] == pytest.approx(0.009)
    assert stats["as_of"] == "2024-06-11"
    assert stats["sources"]["transcripts"]["not_configured"] is True
    # An unkeyed opt-in source does not downgrade the run.
    assert IngestionService._resolve_status(result, stats) == "completed"


def test_cache_key_differs_by_as_of() -> None:
    live = cache_mod._date_key(None, None)
    past = cache_mod._date_key(None, date(2024, 6, 11))
    assert live != past
    assert past.endswith(":asof-2024-06-11")
    assert cache_mod._date_key(None, date(2024, 6, 12)) != past


class _CountingSource(Source):
    source_type = "news"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def fetch(self, ticker: str, *, since=None, as_of=None) -> SourceResult:
        self.calls.append({"as_of": as_of})
        item = SourceItem(source_ref=f"n:{as_of}", span="s", content="c")
        return SourceResult(items=[item], fetched_at=utc_now(), source_type="news")


class _LegacySource(Source):
    source_type = "social"

    async def fetch(self, ticker: str, *, since=None) -> SourceResult:
        return SourceResult(items=[], fetched_at=utc_now(), source_type="social")


@pytest.fixture
def memory_cache(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    store: dict[str, Any] = {}

    async def _get(source, ticker, *, since=None, as_of=None, settings=None):
        return store.get(f"{source}:{ticker}:{cache_mod._date_key(since, as_of)}")

    async def _set(source, ticker, result, *, since=None, as_of=None, settings=None):
        store[f"{source}:{ticker}:{cache_mod._date_key(since, as_of)}"] = result

    async def _acquire(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(orch_mod, "get_cached", _get)
    monkeypatch.setattr(orch_mod, "set_cached", _set)
    monkeypatch.setattr(orch_mod, "acquire", _acquire)
    return store


@pytest.mark.asyncio
async def test_past_dated_run_never_hits_live_cache(memory_cache: dict[str, Any]) -> None:
    source = _CountingSource()
    orch = ResilientIngestionOrchestrator(
        sources={"news": source, "social": _LegacySource()}, settings=SimpleNamespace()
    )
    await orch.fetch_ticker("AAPL", ["news", "social"])
    past = await orch.fetch_ticker("AAPL", ["news", "social"], as_of=date(2024, 6, 11))
    again = await orch.fetch_ticker("AAPL", ["news"], as_of=date(2024, 6, 11))
    assert [c["as_of"] for c in source.calls] == [None, date(2024, 6, 11)]
    assert past.by_source["news"].from_cache is False
    assert past.by_source["social"].error is None  # legacy signature still works
    assert again.by_source["news"].from_cache is True
    assert past.as_of == date(2024, 6, 11)


@pytest.mark.asyncio
async def test_transcripts_without_key_is_empty_not_stub(memory_cache: dict[str, Any]) -> None:
    orch = ResilientIngestionOrchestrator(
        sources={"transcripts": TranscriptsSource()}, settings=SimpleNamespace()
    )
    result = await orch.fetch_ticker("AAPL", ["transcripts"])
    outcome = result.by_source["transcripts"]
    assert outcome.items == []
    assert outcome.error == "vendor_not_configured"
    assert outcome.attempts == 1
    assert memory_cache == {}


@pytest.mark.asyncio
async def test_transcripts_stub_mode_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    monkeypatch.setenv("EXA_API_KEY", "k")
    result = await TranscriptsSource().fetch("AAPL")
    assert result.items == []
    assert result.stub is True


@pytest.mark.asyncio
async def test_transcripts_keyed_builds_bounded_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXA_API_KEY", "k")
    rec = _Recorder({"api.exa.ai": httpx.Response(200, json=_EXA_TRANSCRIPTS)})
    async with _client(rec) as client:
        result = await TranscriptsSource(client=client).fetch(
            "AAPL", as_of=date(2024, 6, 11), company_name="Apple Inc."
        )
    body = rec.exa_body()
    assert "category" not in body
    assert body["numResults"] == 3
    assert body["query"] == "Apple Inc. AAPL earnings call transcript"
    assert body["endPublishedDate"] == "2024-06-11T23:59:59.999Z"
    assert "guidance" in body["contents"]["highlights"]["query"]
    assert set(body["contents"]["highlights"]) == {"query"}
    assert result.vendor_cost_usd == pytest.approx(0.008)
    item = result.items[0]
    assert item.source_ref.startswith("transcript:exa:AAPL:")
    assert item.metadata["authority_score"] == pytest.approx(0.70)
    assert item.metadata["published_at"] == "2024-05-02T22:00:00Z"
    assert item.metadata["url"].startswith("https://www.fool.com/")
    assert "45.5%" in item.content
    assert len(item.span) <= 255


@pytest.mark.asyncio
async def test_transcripts_never_label_filings_as_transcripts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: Exa's "financial report" category returned 10-Qs and 8-Ks, one
    of them another company's, and all were stored as call transcripts."""
    monkeypatch.setenv("EXA_API_KEY", "k")
    rec = _Recorder({"api.exa.ai": httpx.Response(200, json=_LIVE_FILINGS)})
    async with _client(rec) as client:
        result = await TranscriptsSource(client=client).fetch("AAPL", company_name="Apple Inc.")
    assert len(_LIVE_FILINGS["results"]) == 3
    assert result.items == []
    assert result.stub is False
    # The request was still billed, so the cost stays on the result.
    assert result.vendor_cost_usd == pytest.approx(_LIVE_FILINGS["costDollars"]["total"])


@pytest.mark.asyncio
async def test_transcripts_keep_real_call_transcripts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXA_API_KEY", "k")
    rec = _Recorder({"api.exa.ai": httpx.Response(200, json=_LIVE_TRANSCRIPTS)})
    async with _client(rec) as client:
        result = await TranscriptsSource(client=client).fetch("AAPL", company_name="Apple Inc.")
    assert len(result.items) == len(_LIVE_TRANSCRIPTS["results"]) == 3
    assert {i.metadata["document_type"] for i in result.items} == {"earnings_call_transcript"}


@pytest.mark.parametrize(
    ("title", "ticker", "company", "expected"),
    [
        ("Apple (AAPL) Q4 2026 Earnings Call Transcript", "AAPL", "Apple Inc.", True),
        ("Apple Inc. (NASDAQ: AAPL) Q4 2026 Earnings Call Transcript", "AAPL", None, True),
        ("AAPL Q4 2026 earnings call transcript", "AAPL", None, True),
        ("Apple Inc. Q4 2026 Earnings Call Transcript", "AAPL", "Apple Inc.", True),
        ("Earnings call transcript: Apple Q4 2026 beats", "AAPL", "Apple Inc.", True),
        ("Berkshire Hathaway (BRK.B) Q3 Earnings Call Transcript", "BRK-B", None, True),
        ("Apple Inc. Form 10-Q for the period ended June 27, 2026", "AAPL", "Apple Inc.", False),
        ("Apple Inc. Form 8-K filed July 30, 2026", "AAPL", "Apple Inc.", False),
        ("Apple Hospitality REIT (APLE) Q2 Earnings Call Transcript", "AAPL", "Apple Inc.", False),
        ("Apple Hospitality REIT Q2 Earnings Call Transcript", "AAPL", "Apple Inc.", False),
        ("Microsoft (MSFT) Q1 Earnings Call Transcript", "AAPL", "Apple Inc.", False),
        ("Apple Q4 2026 Earnings Call Transcript", "AAPL", None, False),
        ("AT&T Q3 2026 Earnings Call Transcript", "T", None, False),
        ("Read the full transcript of the Apple keynote", "AAPL", "Apple Inc.", False),
        ("Microsoft (MSFT) Earnings Call Transcripts | Business Quant", "MSFT", None, False),
    ],
)
def test_is_company_transcript(
    title: str, ticker: str, company: str | None, expected: bool
) -> None:
    assert is_company_transcript(title, ticker, company) is expected


@pytest.mark.parametrize(
    ("status", "payload", "message", "absent"),
    [
        (403, {"tag": "SNAPSHOT_NOT_ON_PLAN"}, "SNAPSHOT_NOT_ON_PLAN", "API key"),
        (401, {"tag": "INVALID_API_KEY"}, "rejected the API key", "INVALID"),
        (403, None, "rejected the API key", "None"),
    ],
)
@pytest.mark.asyncio
async def test_exa_refusals_are_named_accurately(
    status: int, payload: dict[str, str] | None, message: str, absent: str
) -> None:
    response = httpx.Response(status, json=payload) if payload else httpx.Response(status)
    rec = _Recorder({"api.exa.ai": response})
    async with _client(rec) as client:
        with pytest.raises(VendorNotConfiguredError) as exc:
            await exa_mod.exa_search(client, "secret-key", {"query": "q"}, symbol="AAPL")
    assert message in str(exc.value)
    assert absent not in str(exc.value)
    assert "secret-key" not in str(exc.value)


@pytest.mark.asyncio
async def test_news_stub_mode_stays_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    monkeypatch.setenv("EXA_API_KEY", "k")
    rec = _Recorder({})
    async with _client(rec) as client:
        result = await NewsSource(client=client).fetch("AAPL", as_of=date(2024, 6, 11))
    assert rec.requests == []
    assert result.stub is True
