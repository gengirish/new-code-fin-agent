"""Parse SEC filing HTML into citation-grade section paragraphs."""

from __future__ import annotations

import re
from html import unescape
from typing import Literal

_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_BLOCK_RE = re.compile(r"</(?:p|div|tr|li|h[1-6])>", re.IGNORECASE)
_STRIP_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n{3,}")

_SECTION_START: dict[str, tuple[str, ...]] = {
    "10-K": (
        r"item\s*7[\.\s—\-–]*\s*management['\u2019]?s\s+discussion",
        r"item\s*7[\.\s—\-–]*\s*md\s*&?\s*a",
    ),
    "10-Q": (
        r"item\s*2[\.\s—\-–]*\s*management['\u2019]?s\s+discussion",
        r"item\s*2[\.\s—\-–]*\s*md\s*&?\s*a",
    ),
}

_SECTION_END: dict[str, tuple[str, ...]] = {
    "10-K": (
        r"item\s*7a[\.\s—\-–]",
        r"item\s*8[\.\s—\-–]",
    ),
    "10-Q": (
        r"item\s*3[\.\s—\-–]",
        r"item\s*4[\.\s—\-–]",
    ),
}

_8K_ITEM_RE = re.compile(
    r"item\s+(\d+\.\d+)\s*[\.\-—–]?\s*([^\n]{0,120})",
    re.IGNORECASE,
)

_MIN_PARAGRAPH_LEN = 80
_EXCERPT_MAX_LEN = 500
_FULL_TEXT_R2_THRESHOLD = 32_768


def html_to_text(html: str) -> str:
    """Strip HTML tags and normalize whitespace."""
    without_embedded = _TAG_RE.sub(" ", html)
    with_breaks = _BR_RE.sub("\n", without_embedded)
    with_blocks = _BLOCK_RE.sub("\n", with_breaks)
    plain = _STRIP_RE.sub(" ", with_blocks)
    plain = unescape(plain)
    plain = _WS_RE.sub(" ", plain)
    plain = re.sub(r" *\n *", "\n", plain)
    plain = _NL_RE.sub("\n\n", plain)
    return plain.strip()


def fiscal_year_label(*, form_type: str, filing_date: str, report_date: str = "") -> str:
    """Build a fiscal period label for citation spans."""
    period = report_date or filing_date
    if not period:
        return "FY"
    year = period[:4]
    if form_type == "10-Q" and len(period) >= 7:
        month = int(period[5:7])
        quarter = (month - 1) // 3 + 1
        return f"Q{quarter} {year}"
    return f"FY{year}"


def section_label(form_type: str) -> str:
    if form_type == "10-K":
        return "Item 7"
    if form_type == "10-Q":
        return "Item 2"
    return "body"


def build_span(
    *,
    form_type: str,
    period_label: str,
    section: str,
    paragraph: int,
    item_code: str = "",
) -> str:
    if form_type == "8-K" and item_code:
        return f"8-K {period_label} · Item {item_code} · paragraph {paragraph}"
    return f"{form_type} {period_label} · {section} · paragraph {paragraph}"


def extract_section_text(text: str, form_type: str) -> tuple[str, str] | None:
    """Return (section_name, section_body) for supported forms."""
    if form_type not in _SECTION_START:
        return None
    lowered = text.lower()

    # A 10-K/10-Q names its sections at least twice: once in the table of contents
    # and once at the section itself. Taking the FIRST match returns the contents
    # entry, whose "body" is the next few TOC lines (page numbers and item titles) —
    # syntactically a valid citation, substantively worthless. Evaluate every
    # candidate start and keep the one with the longest body, which is the real
    # section: a TOC entry terminates almost immediately at the following TOC line.
    best_body: str | None = None
    for start_idx in _iter_match_starts(lowered, _SECTION_START[form_type]):
        tail = text[start_idx:]
        end_rel = _find_first_match(tail.lower(), _SECTION_END[form_type], skip=200)
        body = tail[:end_rel].strip() if end_rel is not None else tail.strip()
        body = _strip_section_heading(body, form_type)
        if len(body) < _MIN_PARAGRAPH_LEN:
            continue
        if best_body is None or len(body) > len(best_body):
            best_body = body

    if best_body is None:
        return None
    return section_label(form_type), best_body


def extract_8k_items(text: str) -> list[tuple[str, str]]:
    """Return list of (item_code, item_body) from an 8-K."""
    matches = list(_8K_ITEM_RE.finditer(text))
    if not matches:
        body = text.strip()
        if len(body) >= _MIN_PARAGRAPH_LEN:
            return [("", body[:8000])]
        return []

    items: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        item_code = match.group(1)
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if len(body) >= _MIN_PARAGRAPH_LEN:
            items.append((item_code, body))
    return items


def split_paragraphs(text: str, *, min_len: int = _MIN_PARAGRAPH_LEN) -> list[str]:
    """Split section text into citation-sized paragraphs."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        paragraphs: list[str] = []
        buffer = ""
        for line in lines:
            if paragraphs and _is_continuation_line(line):
                paragraphs[-1] = re.sub(r"\s+", " ", f"{paragraphs[-1]} {line}")
                continue
            if buffer and _is_continuation_line(line):
                buffer = f"{buffer} {line}".strip()
                continue
            if len(line) >= min_len:
                if buffer:
                    if len(buffer) >= min_len:
                        paragraphs.append(re.sub(r"\s+", " ", buffer))
                    buffer = ""
                paragraphs.append(re.sub(r"\s+", " ", line))
                continue
            buffer = f"{buffer} {line}".strip() if buffer else line
        if buffer and len(buffer) >= min_len:
            paragraphs.append(re.sub(r"\s+", " ", buffer))
        if paragraphs:
            return paragraphs

    chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n+", text) if chunk.strip()]
    paragraphs = []
    buffer = ""
    for chunk in chunks:
        candidate = f"{buffer} {chunk}".strip() if buffer else chunk
        if len(candidate) < min_len:
            buffer = candidate
            continue
        paragraphs.append(re.sub(r"\s+", " ", candidate))
        buffer = ""
    if buffer and len(buffer) >= min_len:
        paragraphs.append(re.sub(r"\s+", " ", buffer))
    return paragraphs


def excerpt_text(text: str, *, max_len: int = _EXCERPT_MAX_LEN) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3] + "..."


def should_store_full_text(text: str) -> bool:
    return len(text.encode("utf-8")) >= _FULL_TEXT_R2_THRESHOLD


def filing_content_kind(form_type: str) -> Literal["section", "8k", "metadata"]:
    if form_type in {"10-K", "10-Q"}:
        return "section"
    if form_type == "8-K":
        return "8k"
    return "metadata"


def _iter_match_starts(lowered: str, patterns: tuple[str, ...]) -> list[int]:
    """Every start offset matching any pattern, ascending and de-duplicated."""
    offsets: set[int] = set()
    for pattern in patterns:
        offsets.update(match.start() for match in re.finditer(pattern, lowered))
    return sorted(offsets)


def _find_first_match(
    text: str,
    patterns: tuple[str, ...],
    *,
    skip: int = 0,
) -> int | None:
    best: int | None = None
    for pattern in patterns:
        # Find the first match at or beyond `skip`. Using re.search and then
        # discarding a too-early hit would drop the pattern entirely, even when a
        # later valid match exists — which made a table-of-contents section appear
        # to have no end marker and therefore run to the end of the filing.
        idx = None
        for match in re.finditer(pattern, text):
            if match.start() >= skip:
                idx = match.start()
                break
        if idx is None:
            continue
        if best is None or idx < best:
            best = idx
    return best


def _strip_section_heading(body: str, form_type: str) -> str:
    lines = body.splitlines()
    if not lines:
        return body
    first_line = lines[0].lower()
    for pattern in _SECTION_START.get(form_type, ()):
        if re.search(pattern, first_line):
            remainder = "\n".join(lines[1:]).strip()
            return remainder or body
    return body


def _is_continuation_line(line: str) -> bool:
    if not line:
        return False
    return line[0].islower() or line[0].isdigit() or line[0] in ",.;:-"
