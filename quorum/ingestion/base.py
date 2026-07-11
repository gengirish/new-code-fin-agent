from __future__ import annotations

import hashlib
import os
import re
from abc import ABC, abstractmethod
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, Field


class SourceError(Exception):
    """Raised when a source cannot return normalized data."""


def normalize_ticker(ticker: str) -> str:
    symbol = ticker.upper().strip()
    if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,15}", symbol):
        msg = f"Invalid ticker symbol: {ticker!r}"
        raise SourceError(msg)
    return symbol


def utc_now() -> datetime:
    return datetime.now(UTC)


def deterministic_seed(ticker: str) -> int:
    digest = hashlib.sha256(ticker.upper().encode()).hexdigest()
    return int(digest[:8], 16)


def ingestion_stub_enabled() -> bool:
    return os.environ.get("QUORUM_INGESTION_STUB", "").lower() in ("1", "true", "yes")


class SourceItem(BaseModel):
    source_ref: str
    span: str
    content: str
    metadata: dict = Field(default_factory=dict)


class SourceResult(BaseModel):
    items: list[SourceItem]
    fetched_at: datetime
    source_type: str = ""
    stub: bool = False


class Source(ABC):
    source_type: str

    @abstractmethod
    async def fetch(self, ticker: str, *, since: datetime | None = None) -> SourceResult: ...


def json_safe(obj: Any) -> Any:
    """Recursively convert values for JSON/JSONB storage."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return str(obj)
