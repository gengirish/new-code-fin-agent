"""PDF report generation tests."""

from __future__ import annotations

import pytest

from quorum.services.report_pdf import html_to_pdf_bytes

pytestmark = pytest.mark.unit

_SAMPLE_HTML = """<!DOCTYPE html>
<html><body><h1>Test Report</h1><p>Conviction summary.</p></body></html>"""


def test_html_to_pdf_bytes_produces_pdf_header() -> None:
    pdf = html_to_pdf_bytes(_SAMPLE_HTML)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 100
