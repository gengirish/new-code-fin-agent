"""Text extraction and paragraph chunking for customer-uploaded research files.

Pure functions over bytes: no I/O, no database. Spans carry the page number (PDF only)
and character offsets *within that page's extracted text*, so a citation can be located
again by re-running extraction on the stored file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"
MD = "text/markdown"

# Allowed upload types. Browsers disagree on text/markdown, so type is resolved from the
# extension first and the declared content type must not contradict it.
EXTENSION_CONTENT_TYPES: dict[str, str] = {
    ".pdf": PDF,
    ".docx": DOCX,
    ".txt": TXT,
    ".md": MD,
    ".markdown": MD,
}
_COMPATIBLE_DECLARED: dict[str, frozenset[str]] = {
    PDF: frozenset({PDF}),
    DOCX: frozenset({DOCX}),
    TXT: frozenset({TXT}),
    MD: frozenset({MD, TXT, "text/x-markdown"}),
}

MIN_CHUNK_CHARS = 120
MAX_CHUNK_CHARS = 1500
MAX_CHUNKS_PER_DOCUMENT = 2000

_PARAGRAPH = re.compile(r"\S(?:.|\n)*?(?=\n[ \t]*\n|\Z)")


class DocumentExtractionError(ValueError):
    """The file could not be read or contained no extractable text."""


@dataclass(frozen=True)
class Page:
    number: int | None  # 1-based for PDF; None for formats without pages
    text: str


@dataclass(frozen=True)
class Chunk:
    page: int | None
    paragraph: int  # 1-based, within the page
    start: int
    end: int
    text: str

    @property
    def span_label(self) -> str:
        label = f"¶{self.paragraph}"
        return f"p.{self.page} {label}" if self.page is not None else label


def resolve_content_type(filename: str, declared: str | None) -> str | None:
    """Canonical content type for an allowed upload, or None if the type is not allowed."""
    name = filename.lower()
    dot = name.rfind(".")
    canonical = EXTENSION_CONTENT_TYPES.get(name[dot:]) if dot >= 0 else None
    if canonical is None:
        return None
    base = (declared or "").split(";")[0].strip().lower()
    if base and base != "application/octet-stream" and base not in _COMPATIBLE_DECLARED[canonical]:
        return None
    return canonical


def _clean(text: str) -> str:
    return text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")


def _extract_pdf(data: bytes) -> list[Page]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise DocumentExtractionError("PDF is password-protected")
        return [Page(i, _clean(p.extract_text() or "")) for i, p in enumerate(reader.pages, 1)]
    except DocumentExtractionError:
        raise
    except (PyPdfError, ValueError, KeyError, OSError) as exc:
        raise DocumentExtractionError(f"Could not read PDF: {exc}") from exc


def _extract_docx(data: bytes) -> list[Page]:
    from docx import Document

    try:
        doc = Document(BytesIO(data))
    except Exception as exc:  # python-docx raises assorted zip/xml errors on bad input
        raise DocumentExtractionError(f"Could not read DOCX: {exc}") from exc
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return [Page(None, _clean("\n\n".join(parts)))]


def _extract_text(data: bytes) -> list[Page]:
    try:
        return [Page(None, _clean(data.decode("utf-8-sig")))]
    except UnicodeDecodeError:
        return [Page(None, _clean(data.decode("latin-1")))]


def extract_pages(data: bytes, content_type: str) -> list[Page]:
    if content_type == PDF:
        pages = _extract_pdf(data)
    elif content_type == DOCX:
        pages = _extract_docx(data)
    elif content_type in (TXT, MD):
        pages = _extract_text(data)
    else:
        raise DocumentExtractionError(f"Unsupported content type: {content_type}")
    if not any(p.text.strip() for p in pages):
        raise DocumentExtractionError("No extractable text (scanned or empty document)")
    return pages


def _split_long(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Split [start, end) into windows of at most MAX_CHUNK_CHARS, breaking at whitespace."""
    windows: list[tuple[int, int]] = []
    while end - start > MAX_CHUNK_CHARS:
        cut = text.rfind(" ", start + MIN_CHUNK_CHARS, start + MAX_CHUNK_CHARS)
        cut = cut if cut > start else start + MAX_CHUNK_CHARS
        windows.append((start, cut))
        start = cut
        while start < end and text[start].isspace():
            start += 1
    if start < end:
        windows.append((start, end))
    return windows


def chunk_page(page: Page) -> list[Chunk]:
    """Paragraph spans for one page; tiny paragraphs are merged into their neighbour."""
    text = page.text
    ranges: list[tuple[int, int]] = []
    group: tuple[int, int] | None = None
    for match in _PARAGRAPH.finditer(text):
        start, end = match.start(), match.end()
        group = (group[0], end) if group else (start, end)
        if group[1] - group[0] >= MIN_CHUNK_CHARS:
            ranges.append(group)
            group = None
    if group:
        ranges.append(group)

    chunks: list[Chunk] = []
    for start, end in ranges:
        for s, e in _split_long(text, start, end):
            body = text[s:e].strip()
            if body:
                chunks.append(Chunk(page.number, len(chunks) + 1, s, e, body))
    return chunks


def chunk_pages(pages: list[Page]) -> list[Chunk]:
    chunks = [c for page in pages for c in chunk_page(page)]
    return chunks[:MAX_CHUNKS_PER_DOCUMENT]
