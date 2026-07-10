"""Build SourceItem rows from parsed SEC filing text."""

from __future__ import annotations

import re
from typing import Any

from quorum.infra.storage import StorageClient, get_storage_client
from quorum.ingestion.base import SourceItem
from quorum.ingestion.sec_filing_text import (
    build_span,
    excerpt_text,
    extract_8k_items,
    extract_section_text,
    fiscal_year_label,
    html_to_text,
    section_label,
    should_store_full_text,
    split_paragraphs,
)

_SNIPPET_MAX_LEN = 500
_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"


def filing_metadata(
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
) -> dict[str, Any]:
    return {
        "ticker": ticker,
        "cik": cik,
        "form_type": form_type,
        "filing_date": filing_date,
        "report_date": report_date or None,
        "accession_number": accession,
        "accession_slug": accession_slug,
        "primary_document": primary_doc,
        "description": description,
        "edgar_url": (
            f"{_ARCHIVES_BASE}/{int(cik)}/{accession_slug}/{primary_doc}"
            if primary_doc
            else None
        ),
    }


def paragraph_items_from_text(
    *,
    plain_text: str,
    form_type: str,
    period_label: str,
    accession: str,
    base_metadata: dict[str, Any],
    max_paragraphs: int,
) -> list[SourceItem]:
    items: list[SourceItem] = []
    if form_type in {"10-K", "10-Q"}:
        section = extract_section_text(plain_text, form_type)
        if section is None:
            return []
        section_name, section_body = section
        paragraphs = split_paragraphs(section_body)[:max_paragraphs]
        for paragraph_index, paragraph in enumerate(paragraphs, start=1):
            source_ref = f"sec:{accession}:{form_type}:{section_name}:p{paragraph_index}"
            span = build_span(
                form_type=form_type,
                period_label=period_label,
                section=section_name,
                paragraph=paragraph_index,
            )
            items.append(
                SourceItem(
                    source_ref=source_ref,
                    span=span,
                    content=excerpt_text(paragraph),
                    metadata={
                        **base_metadata,
                        "section": section_name,
                        "paragraph_index": paragraph_index,
                        "content_kind": "filing_section",
                    },
                )
            )
        return items

    if form_type == "8-K":
        for item_code, item_body in extract_8k_items(plain_text):
            paragraphs = split_paragraphs(item_body)[:max_paragraphs]
            for paragraph_index, paragraph in enumerate(paragraphs, start=1):
                source_ref = f"sec:{accession}:8-K:{item_code or 'body'}:p{paragraph_index}"
                span = build_span(
                    form_type=form_type,
                    period_label=period_label,
                    section=section_label(form_type),
                    paragraph=paragraph_index,
                    item_code=item_code,
                )
                items.append(
                    SourceItem(
                        source_ref=source_ref,
                        span=span,
                        content=excerpt_text(paragraph),
                        metadata={
                            **base_metadata,
                            "item_code": item_code or None,
                            "paragraph_index": paragraph_index,
                            "content_kind": "filing_8k_item",
                        },
                    )
                )
            if items:
                return items[:max_paragraphs]
    return items


def items_from_filing_html(
    *,
    filing_html: str,
    form_type: str,
    filing_date: str,
    report_date: str,
    accession: str,
    base_metadata: dict[str, Any],
    max_paragraphs: int,
) -> list[SourceItem]:
    plain_text = html_to_text(filing_html)
    period_label = fiscal_year_label(
        form_type=form_type,
        filing_date=filing_date,
        report_date=report_date,
    )
    return paragraph_items_from_text(
        plain_text=plain_text,
        form_type=form_type,
        period_label=period_label,
        accession=accession,
        base_metadata=base_metadata,
        max_paragraphs=max_paragraphs,
    )


async def maybe_store_full_text(
    plain_text: str,
    *,
    cik: str,
    accession_slug: str,
    primary_doc: str,
    storage: StorageClient | None = None,
) -> str | None:
    if not should_store_full_text(plain_text):
        return None
    client = storage or get_storage_client()
    safe_doc = primary_doc.replace("/", "_")
    key = f"sec-filings/{cik}/{accession_slug}/{safe_doc}.txt"
    await client.upload(key, plain_text.encode("utf-8"), content_type="text/plain")
    return key


def metadata_item(
    metadata: dict[str, Any],
    *,
    ticker: str,
    description: str,
) -> SourceItem:
    form_type = str(metadata.get("form_type") or "")
    filing_date = str(metadata.get("filing_date") or "")
    accession = str(metadata.get("accession_number") or "")
    primary_doc = str(metadata.get("primary_document") or "")
    source_ref = f"sec:{accession}:{form_type}"
    span = f"{form_type} · filed {filing_date} · accession {accession}"
    return SourceItem(
        source_ref=source_ref,
        span=span,
        content=filing_snippet(
            ticker=ticker,
            form_type=form_type,
            filing_date=filing_date,
            description=description,
            primary_doc=primary_doc,
        ),
        metadata={**metadata, "content_kind": "filing_metadata"},
    )


def filing_snippet(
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
