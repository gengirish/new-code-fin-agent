"""SEC EDGAR filing ingestion via data.sec.gov."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from quorum.infra.storage import StorageClient
from quorum.ingestion.base import (
    NoMarketDataError,
    Source,
    SourceItem,
    SourceResult,
    VendorRateLimitError,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    raise_for_throttle,
    utc_now,
)
from quorum.ingestion.rate_limit import acquire
from quorum.ingestion.sec_filing_items import (
    filing_metadata,
    items_from_filing_html,
    maybe_store_full_text,
    metadata_item,
)
from quorum.ingestion.sec_filing_text import html_to_text

logger = logging.getLogger(__name__)

_SEC_DATA_BASE = "https://data.sec.gov"
_SEC_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"
_TICKER_CIK_URL = "https://www.sec.gov/include/ticker.txt"
_USER_AGENT = "Quorum/0.1 (research ingestion; contact@quorum.local)"
_TIMEOUT_SECONDS = 20.0
_FILING_FORMS = frozenset({"10-K", "10-Q", "8-K"})
_MAX_FILINGS = 5
_MAX_PARAGRAPHS_PER_FILING = 2
_MAX_TOTAL_ITEMS = 10
# EDGAR answers excessive traffic with 403, not 429.
_SEC_THROTTLE_STATUSES = frozenset({403, 429})


class SECEdgarSource(Source):
    """Fetch recent SEC filings with citation-grade section paragraphs."""

    source_type = "sec_edgar"

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        storage: StorageClient | None = None,
        max_filings: int = _MAX_FILINGS,
        max_paragraphs_per_filing: int = _MAX_PARAGRAPHS_PER_FILING,
    ) -> None:
        self._client = client
        self._owns_client = client is None
        self._storage = storage
        self._cik_cache: dict[str, str] = {}
        self._max_filings = max_filings
        self._max_paragraphs_per_filing = max_paragraphs_per_filing

    async def fetch(
        self,
        ticker: str,
        *,
        since: datetime | None = None,
    ) -> SourceResult:
        symbol = normalize_ticker(ticker)
        if ingestion_stub_enabled():
            return self._stub_result(symbol)

        client = self._client or httpx.AsyncClient(
            timeout=_TIMEOUT_SECONDS,
            headers=self._headers(),
        )
        try:
            cik = await self._resolve_cik(client, symbol, requested=ticker)
            if not cik:
                raise NoMarketDataError(ticker, symbol, "SEC ticker.txt has no CIK for this symbol")
            submissions = await self._fetch_submissions(client, cik)
            items = await self._build_items_from_submissions(
                client,
                symbol,
                cik,
                submissions,
                since=since,
            )
            if not items:
                # Live mode declines; it never substitutes stub filing text.
                raise NoMarketDataError(ticker, symbol, "no SEC filings in the window")
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
            )
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            # Propagate: the orchestrator retries transport faults, then records them.
            logger.warning("SEC fetch failed for %s: %s", symbol, exc)
            raise
        finally:
            if self._owns_client and self._client is None:
                await client.aclose()

    @staticmethod
    def _headers(*, host: str = "data.sec.gov") -> dict[str, str]:
        return {
            "User-Agent": _USER_AGENT,
            "Accept-Encoding": "gzip, deflate",
            "Host": host,
        }

    async def _resolve_cik(
        self,
        client: httpx.AsyncClient,
        ticker: str,
        *,
        requested: str | None = None,
    ) -> str | None:
        if ticker in self._cik_cache:
            return self._cik_cache[ticker]
        if not await acquire("sec_edgar"):
            msg = f"Local SEC rate limiter exhausted resolving CIK for {ticker}"
            raise VendorRateLimitError(msg)
        response = await client.get(
            _TICKER_CIK_URL,
            headers=self._headers(host="www.sec.gov"),
        )
        raise_for_throttle(
            response,
            vendor="SEC EDGAR ticker map",
            symbol=ticker,
            statuses=_SEC_THROTTLE_STATUSES,
        )
        response.raise_for_status()
        for line in response.text.strip().splitlines():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                symbol, cik = parts
                self._cik_cache[symbol.upper()] = cik.zfill(10)
        return self._cik_cache.get(ticker)

    async def _fetch_submissions(self, client: httpx.AsyncClient, cik: str) -> dict[str, Any]:
        if not await acquire("sec_edgar"):
            msg = "SEC rate limit exceeded fetching submissions"
            raise VendorRateLimitError(msg)
        url = f"{_SEC_DATA_BASE}/submissions/CIK{cik}.json"
        response = await client.get(url, headers=self._headers())
        raise_for_throttle(
            response,
            vendor="SEC EDGAR submissions",
            symbol=cik,
            statuses=_SEC_THROTTLE_STATUSES,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise NoMarketDataError(cik, cik, "unexpected SEC submissions payload")
        return payload

    async def _build_items_from_submissions(
        self,
        client: httpx.AsyncClient,
        ticker: str,
        cik: str,
        submissions: dict[str, Any],
        *,
        since: datetime | None,
    ) -> list[SourceItem]:
        recent = submissions.get("filings", {}).get("recent") or {}
        accession_numbers: list[str] = recent.get("accessionNumber") or []
        forms: list[str] = recent.get("form") or []
        filing_dates: list[str] = recent.get("filingDate") or []
        primary_docs: list[str] = recent.get("primaryDocument") or []
        descriptions: list[str] = recent.get("primaryDocDescription") or []
        report_dates: list[str] = recent.get("reportDate") or []

        items: list[SourceItem] = []
        filings_seen = 0
        for index in range(min(len(accession_numbers), 20)):
            if len(items) >= _MAX_TOTAL_ITEMS or filings_seen >= self._max_filings:
                break
            form_type = forms[index] if index < len(forms) else ""
            if form_type not in _FILING_FORMS:
                continue
            filing_date = filing_dates[index] if index < len(filing_dates) else ""
            if since is not None and filing_date:
                filed_at = datetime.fromisoformat(filing_date).replace(tzinfo=utc_now().tzinfo)
                if filed_at < since:
                    continue

            accession = accession_numbers[index]
            primary_doc = primary_docs[index] if index < len(primary_docs) else ""
            description = descriptions[index] if index < len(descriptions) else form_type
            report_date = report_dates[index] if index < len(report_dates) else ""
            accession_slug = accession.replace("-", "")
            filings_seen += 1

            filing_items = await self._items_for_filing(
                client,
                ticker=ticker,
                cik=cik,
                form_type=form_type,
                filing_date=filing_date,
                report_date=report_date,
                accession=accession,
                accession_slug=accession_slug,
                primary_doc=primary_doc,
                description=description,
            )
            items.extend(filing_items)
        return items[:_MAX_TOTAL_ITEMS]

    async def _items_for_filing(
        self,
        client: httpx.AsyncClient,
        *,
        ticker: str,
        cik: str,
        form_type: str,
        filing_date: str,
        report_date: str,
        accession: str,
        accession_slug: str,
        primary_doc: str,
        description: str,
    ) -> list[SourceItem]:
        base_metadata = filing_metadata(
            ticker=ticker,
            cik=cik,
            form_type=form_type,
            filing_date=filing_date,
            report_date=report_date,
            accession=accession,
            accession_slug=accession_slug,
            primary_doc=primary_doc,
            description=description,
        )
        if not primary_doc:
            return [metadata_item(base_metadata, ticker=ticker, description=description)]

        filing_html = await self._fetch_filing_document(
            client,
            cik=cik,
            accession_slug=accession_slug,
            primary_doc=primary_doc,
        )
        if not filing_html:
            return [metadata_item(base_metadata, ticker=ticker, description=description)]

        plain_text = html_to_text(filing_html)
        storage_key = await maybe_store_full_text(
            plain_text,
            cik=cik,
            accession_slug=accession_slug,
            primary_doc=primary_doc,
            storage=self._storage,
        )
        if storage_key:
            base_metadata["storage_key"] = storage_key
            base_metadata["full_text_bytes"] = len(plain_text.encode("utf-8"))

        content_items = items_from_filing_html(
            filing_html=filing_html,
            form_type=form_type,
            filing_date=filing_date,
            report_date=report_date,
            accession=accession,
            base_metadata=base_metadata,
            max_paragraphs=self._max_paragraphs_per_filing,
        )
        if content_items:
            return content_items
        return [metadata_item(base_metadata, ticker=ticker, description=description)]

    async def _fetch_filing_document(
        self,
        client: httpx.AsyncClient,
        *,
        cik: str,
        accession_slug: str,
        primary_doc: str,
    ) -> str | None:
        if not await acquire("sec_edgar"):
            logger.warning("SEC rate limit hit fetching filing %s", accession_slug)
            return None
        url = f"{_SEC_ARCHIVES_BASE}/{int(cik)}/{accession_slug}/{primary_doc}"
        try:
            response = await client.get(url, headers=self._headers(host="www.sec.gov"))
            raise_for_throttle(
                response,
                vendor="SEC EDGAR archives",
                symbol=accession_slug,
                statuses=_SEC_THROTTLE_STATUSES,
            )
            response.raise_for_status()
            return response.text
        # A single unreadable document degrades to filing metadata; only the
        # whole-source failures above are worth propagating a typed error for.
        except (httpx.HTTPError, VendorRateLimitError) as exc:
            logger.warning("SEC filing document fetch failed url=%s error=%s", url, exc)
            return None

    def _stub_result(self, ticker: str, *, reason: str = "QUORUM_INGESTION_STUB") -> SourceResult:
        seed = deterministic_seed(ticker)
        year = 2024 + (seed % 2)
        accession = f"{seed % 900 + 100:03d}-24-{seed % 900000 + 100000:06d}"
        form_type = ("10-K", "10-Q", "8-K")[seed % 3]
        filing_date = f"{year}-{(seed % 12) + 1:02d}-15"
        source_ref = f"sec:{accession}:{form_type}"
        content = (
            f"[STUB] {ticker} {form_type} filed {filing_date}. "
            f"Accession {accession}. Synthetic filing snippet for Phase 2 development."
        )
        item = SourceItem(
            source_ref=source_ref,
            span=f"{form_type} · filed {filing_date} · accession {accession} · STUB",
            content=content,
            metadata={
                "ticker": ticker,
                "cik": f"{seed % 9000000 + 1000000:010d}",
                "form_type": form_type,
                "filing_date": filing_date,
                "accession_number": accession,
                "primary_document": f"{ticker.lower()}-{form_type.lower()}.htm",
                "stub": True,
                "stub_reason": reason,
            },
        )
        return SourceResult(
            items=[item],
            fetched_at=utc_now(),
            source_type=self.source_type,
            stub=True,
        )
