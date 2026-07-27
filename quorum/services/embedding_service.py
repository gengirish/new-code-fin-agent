"""Text embeddings — Google Generative AI when configured, deterministic stub otherwise."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import os
import struct
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quorum.config import Settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 1536
# gemini-embedding-001 (GA) — text-embedding-004 is no longer served on v1beta.
# MRL: request EMBEDDING_DIM directly so vectors match the vector(1536) column.
_GOOGLE_EMBED_MODEL = "models/gemini-embedding-001"


def _google_api_key(_settings: Settings | None) -> str | None:
    for env_name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        value = (os.environ.get(env_name) or "").strip()
        if value:
            return value
    return None


def stub_embed(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic pseudo-embedding when no embed API is configured."""
    digest = hashlib.sha256(text.encode()).digest()
    values: list[float] = []
    while len(values) < dim:
        for i in range(0, len(digest), 4):
            chunk = digest[i : i + 4]
            if len(chunk) < 4:
                chunk = chunk.ljust(4, b"\0")
            raw = struct.unpack("!i", chunk)[0]
            values.append((raw % 10000) / 10000.0)
            if len(values) >= dim:
                break
        digest = hashlib.sha256(digest).digest()

    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [round(v / norm, 8) for v in values]


def _fit_dimension(vector: list[float], dim: int = EMBEDDING_DIM) -> list[float]:
    trimmed = vector[:dim] if len(vector) > dim else vector + [0.0] * (dim - len(vector))
    # Always unit-normalize: gemini-embedding-001 returns unnormalized vectors for
    # output_dimensionality < 3072, and stub_embed is normalized — keep them consistent.
    norm = math.sqrt(sum(v * v for v in trimmed)) or 1.0
    return [round(v / norm, 8) for v in trimmed]


def _google_embed_sync(text: str, api_key: str) -> list[float]:
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    result = genai.embed_content(
        model=_GOOGLE_EMBED_MODEL,
        content=text,
        task_type="retrieval_document",
        output_dimensionality=EMBEDDING_DIM,
    )
    embedding = result.get("embedding")
    if embedding is None:
        msg = "Google embedding response missing embedding vector"
        raise RuntimeError(msg)
    values = list(embedding)
    return _fit_dimension(values)


async def embed_text(text: str, *, settings: Settings | None = None) -> tuple[list[float], str]:
    """Return ``(vector, source)`` where source is ``google`` or ``stub``."""
    api_key = _google_api_key(settings)
    if api_key:
        try:
            vector = await asyncio.to_thread(_google_embed_sync, text, api_key)
            logger.debug("embed_text source=google dim=%d", len(vector))
            return vector, "google"
        except Exception:
            logger.exception("Google embedding failed; falling back to stub")
    vector = stub_embed(text)
    logger.debug("embed_text source=stub dim=%d", len(vector))
    return vector, "stub"
