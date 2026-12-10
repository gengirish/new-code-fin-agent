"""Unit tests for SEC EDGAR ingestion depth (Phase C)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from quorum.ingestion.base import NoMarketDataError
from quorum.ingestion.sec import SECEdgarSource
from quorum.ingestion.sec_filing_text import (
    build_span,
    extract_section_text,
    fiscal_year_label,
    html_to_text,
    should_store_full_text,
    split_paragraphs,
)

pytestmark = pytest.mark.unit

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sec"
_SAMPLE_10K_HTML = (_FIXTURES / "sample_10k_item7.html").read_text(encoding="utf-8")
_SUBMISSIONS = json.loads((_FIXTURES / "sample_submissions.json").read_text(encoding="utf-8"))


class _FakeResponse:
    def __init__(self, *, text: str = "", json_data: Any = None, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code
        self._json = json_data

    def json(self) -> Any:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "https://example.com"),
                response=httpx.Response(self.status_code),
            )


def test_html_to_text_extracts_item7_paragraphs() -> None:
    plain = html_to_text(_SAMPLE_10K_HTML)
    section = extract_section_text(plain, "10-K")
    assert section is not None
    section_name, section_body = section
    assert section_name == "Item 7"
    paragraphs = split_paragraphs(section_body)
    assert len(paragraphs) >= 2
    assert "Revenue increased 10%" in paragraphs[0]
    assert "Operating margins expanded" in paragraphs[1]


def test_build_span_is_citation_grade() -> None:
    span = build_span(
        form_type="10-K",
        period_label="FY2024",
        section="Item 7",
        paragraph=3,
    )
    assert span == "10-K FY2024 · Item 7 · paragraph 3"


def test_fiscal_year_label_uses_report_date() -> None:
    assert (
        fiscal_year_label(form_type="10-K", filing_date="2024-11-01", report_date="2024-09-28")
        == "FY2024"
    )
    assert (
        fiscal_year_label(form_type="10-Q", filing_date="2024-08-02", report_date="2024-06-29")
        == "Q2 2024"
    )


def test_should_store_full_text_threshold() -> None:
    assert should_store_full_text("x" * 1000) is False
    assert should_store_full_text("x" * 40000) is True


@pytest.mark.asyncio
async def test_sec_fetch_returns_citation_spans_from_mocked_filing() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)

    async def _fake_get(url: str, **kwargs: object) -> _FakeResponse:
        if "ticker.txt" in url:
            return _FakeResponse(text="AAPL\t320193\n")
        if "submissions/CIK" in url:
            return _FakeResponse(json_data=_SUBMISSIONS)
        if "Archives/edgar/data" in url and "aapl-20240928.htm" in url:
            return _FakeResponse(text=_SAMPLE_10K_HTML)
        if "Archives/edgar/data" in url:
            return _FakeResponse(status_code=404)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_fake_get)
    storage = AsyncMock()
    storage.upload = AsyncMock(return_value="stub://bucket/key")

    source = SECEdgarSource(
        client=client,
        storage=storage,
        max_filings=1,
        max_paragraphs_per_filing=2,
    )

    with patch("quorum.ingestion.sec.acquire", new=AsyncMock(return_value=True)):
        result = await source.fetch("AAPL")

    assert result.stub is False
    assert len(result.items) >= 2
    live_items = [
        item for item in result.items if item.metadata.get("content_kind") == "filing_section"
    ]
    assert len(live_items) == 2
    assert live_items[0].span == "10-K FY2024 · Item 7 · paragraph 1"
    assert "Revenue increased 10%" in live_items[0].content
    assert live_items[0].metadata["section"] == "Item 7"
    assert live_items[0].metadata["paragraph_index"] == 1
    assert "accession_number" in live_items[0].metadata


@pytest.mark.asyncio
async def test_sec_fetch_falls_back_to_metadata_when_document_missing() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)

    async def _fake_get(url: str, **kwargs: object) -> _FakeResponse:
        if "ticker.txt" in url:
            return _FakeResponse(text="MSFT\t789019\n")
        if "submissions/CIK" in url:
            payload = {
                "filings": {
                    "recent": {
                        "accessionNumber": ["0000789019-24-000001"],
                        "form": ["10-K"],
                        "filingDate": ["2024-07-30"],
                        "reportDate": ["2024-06-30"],
                        "primaryDocument": ["missing-doc.htm"],
                        "primaryDocDescription": ["10-K"],
                    }
                }
            }
            return _FakeResponse(json_data=payload)
        if "Archives/edgar/data" in url:
            return _FakeResponse(status_code=404)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_fake_get)
    source = SECEdgarSource(client=client, max_filings=1)

    with patch("quorum.ingestion.sec.acquire", new=AsyncMock(return_value=True)):
        result = await source.fetch("MSFT")

    assert result.stub is False
    assert len(result.items) == 1
    item = result.items[0]
    assert item.metadata["content_kind"] == "filing_metadata"
    assert "accession" in item.span
    assert "MSFT 10-K filed" in item.content


@pytest.mark.asyncio
async def test_sec_fetch_respects_since_filter() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)

    async def _fake_get(url: str, **kwargs: object) -> _FakeResponse:
        if "ticker.txt" in url:
            return _FakeResponse(text="AAPL\t320193\n")
        if "submissions/CIK" in url:
            return _FakeResponse(json_data=_SUBMISSIONS)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_fake_get)
    source = SECEdgarSource(client=client)

    since = datetime(2024, 12, 1, tzinfo=UTC)
    with (
        patch("quorum.ingestion.sec.acquire", new=AsyncMock(return_value=True)),
        pytest.raises(NoMarketDataError, match="no SEC filings in the window"),
    ):
        # Live mode declines; it never substitutes stub filing text (D10).
        await source.fetch("AAPL", since=since)


@pytest.mark.asyncio
async def test_sec_fetch_uses_stub_when_env_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "1")
    source = SECEdgarSource()
    result = await source.fetch("AAPL")
    assert result.stub is True
    assert "STUB" in result.items[0].span


@pytest.mark.asyncio
async def test_sec_fetch_stores_large_filing_in_r2() -> None:
    large_body = "Item 7. Management's Discussion and Analysis\n\n" + ("Revenue grew. " * 5000)
    large_html = f"<html><body><div>{large_body}</div></body></html>"

    client = AsyncMock(spec=httpx.AsyncClient)

    async def _fake_get(url: str, **kwargs: object) -> _FakeResponse:
        if "ticker.txt" in url:
            return _FakeResponse(text="AAPL\t320193\n")
        if "submissions/CIK" in url:
            payload = {
                "filings": {
                    "recent": {
                        "accessionNumber": ["0000320193-24-000123"],
                        "form": ["10-K"],
                        "filingDate": ["2024-11-01"],
                        "reportDate": ["2024-09-28"],
                        "primaryDocument": ["aapl-large.htm"],
                        "primaryDocDescription": ["10-K"],
                    }
                }
            }
            return _FakeResponse(json_data=payload)
        if "aapl-large.htm" in url:
            return _FakeResponse(text=large_html)
        raise AssertionError(f"unexpected URL: {url}")

    client.get = AsyncMock(side_effect=_fake_get)
    storage = AsyncMock()
    storage.upload = AsyncMock(return_value="stub://bucket/sec-filings/key.txt")

    source = SECEdgarSource(
        client=client,
        storage=storage,
        max_filings=1,
        max_paragraphs_per_filing=1,
    )

    with patch("quorum.ingestion.sec.acquire", new=AsyncMock(return_value=True)):
        result = await source.fetch("AAPL")

    assert result.stub is False
    storage.upload.assert_awaited_once()
    item = result.items[0]
    assert item.metadata.get("storage_key")
    assert item.metadata.get("full_text_bytes", 0) >= 32768
