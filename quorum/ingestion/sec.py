"""SEC EDGAR filing ingestion via data.sec.gov."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

import httpx

from quorum.ingestion.base import (
    Source,
    SourceError,
    SourceItem,
    SourceResult,
    deterministic_seed,
    ingestion_stub_enabled,
    normalize_ticker,
    utc_now,
)

logger = logging.getLogger(__name__)

_SEC_DATA_BASE = "https://data.sec.gov"
_TICKER_CIK_URL = "https://www.sec.gov/include/ticker.txt"
_USER_AGENT = "Quorum/0.1 (research ingestion; contact@quorum.local)"
_TIMEOUT_SECONDS = 20.0
_FILING_FORMS = frozenset({"10-K", "10-Q", "8-K"})
_SNIPPET_MAX_LEN = 500


class SECEdgarSource(Source):
    """Fetch recent SEC filings and normalize accession-based snippets."""

    source_type = "sec_edgar"

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client
        self._owns_client = client is None
        self._cik_cache: dict[str, str] = {}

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
            cik = await self._resolve_cik(client, symbol)
            if not cik:
                msg = f"CIK not found for ticker {symbol}"
                raise SourceError(msg)
            submissions = await self._fetch_submissions(client, cik)
            items = self._normalize_submissions(symbol, cik, submissions, since=since)
            if not items:
                return self._stub_result(symbol, reason="no_filings_in_window")
            return SourceResult(
                items=items,
                fetched_at=utc_now(),
                source_type=self.source_type,
                stub=False,
            )
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            logger.warning("SEC fetch failed for %s, using stub: %s", symbol, exc)
            return self._stub_result(symbol, reason="network_unavailable")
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

    async def _resolve_cik(self, client: httpx.AsyncClient, ticker: str) -> str | None:
        if ticker in self._cik_cache:
            return self._cik_cache[ticker]
        response = await client.get(
            _TICKER_CIK_URL,
            headers=self._headers(host="www.sec.gov"),
        )
        response.raise_for_status()
        for line in response.text.strip().splitlines():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                symbol, cik = parts
                self._cik_cache[symbol.upper()] = cik.zfill(10)
        return self._cik_cache.get(ticker)

    async def _fetch_submissions(self, client: httpx.AsyncClient, cik: str) -> dict[str, Any]:
        url = f"{_SEC_DATA_BASE}/submissions/CIK{cik}.json"
        response = await client.get(url, headers=self._headers())
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            msg = f"Unexpected SEC submissions payload for CIK {cik}"
            raise SourceError(msg)
        return payload

    def _normalize_submissions(
        self,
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

        items: list[SourceItem] = []
        for index in range(min(len(accession_numbers), 20)):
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
            accession_slug = accession.replace("-", "")
            source_ref = f"sec:{accession}:{form_type}"
            span = f"{form_type} · filed {filing_date} · accession {accession}"
            content = self._filing_snippet(
                ticker=ticker,
                form_type=form_type,
                filing_date=filing_date,
                description=description,
                primary_doc=primary_doc,
            )
            items.append(
                SourceItem(
                    source_ref=source_ref,
                    span=span,
                    content=content,
                    metadata={
                        "ticker": ticker,
                        "cik": cik,
                        "form_type": form_type,
                        "filing_date": filing_date,
                        "accession_number": accession,
                        "accession_slug": accession_slug,
                        "primary_document": primary_doc,
                        "description": description,
                        "edgar_url": (
                            f"https://www.sec.gov/Archives/edgar/data/"
                            f"{int(cik)}/{accession_slug}/{primary_doc}"
                            if primary_doc
                            else None
                        ),
                    },
                )
            )
            if len(items) >= 5:
                break
        return items

    @staticmethod
    def _filing_snippet(
        *,
        ticker: str,
        form_type: str,
        filing_date: str,
        description: str,
        primary_doc: str,
    ) -> str:
        text = (
            f"{ticker} {form_type} filed {filing_date}. "
            f"Primary document: {primary_doc or 'n/a'}. "
            f"Summary: {description or form_type}."
        )
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > _SNIPPET_MAX_LEN:
            return text[: _SNIPPET_MAX_LEN - 3] + "..."
        return text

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
