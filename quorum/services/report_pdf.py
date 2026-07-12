"""HTML → PDF conversion for investment thesis reports."""

from __future__ import annotations

import asyncio
import logging
from io import BytesIO

logger = logging.getLogger(__name__)


def html_to_pdf_bytes(html: str) -> bytes:
    """Convert rendered report HTML to PDF bytes (sync — run in thread pool)."""
    from xhtml2pdf import pisa

    buffer = BytesIO()
    status = pisa.CreatePDF(html, dest=buffer, encoding="utf-8")
    if status.err:
        msg = "PDF generation failed"
        raise RuntimeError(msg)
    return buffer.getvalue()


async def html_to_pdf(html: str) -> bytes:
    return await asyncio.to_thread(html_to_pdf_bytes, html)
