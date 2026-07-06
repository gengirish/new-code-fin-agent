"""Unit tests for embedding_service — stub fallback and dimension."""

from __future__ import annotations

import pytest
from quorum.services.embedding_service import EMBEDDING_DIM, embed_text, stub_embed

pytestmark = pytest.mark.unit


class TestStubEmbed:
    def test_dimension_is_1536(self) -> None:
        vector = stub_embed("hello quorum")
        assert len(vector) == EMBEDDING_DIM

    def test_deterministic(self) -> None:
        text = "AAPL buy thesis with high conviction"
        assert stub_embed(text) == stub_embed(text)

    def test_different_texts_differ(self) -> None:
        assert stub_embed("alpha") != stub_embed("beta")

    def test_unit_norm(self) -> None:
        vector = stub_embed("normalized check")
        norm = sum(v * v for v in vector) ** 0.5
        assert abs(norm - 1.0) < 1e-6


@pytest.mark.asyncio
async def test_embed_text_falls_back_to_stub_without_google_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    vector, source = await embed_text("lesson about MSFT hold", settings=None)

    assert source == "stub"
    assert len(vector) == EMBEDDING_DIM
    assert vector == stub_embed("lesson about MSFT hold")


@pytest.mark.asyncio
async def test_embed_text_google_failure_falls_back_to_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-key-for-test")

    def _boom(_text: str, _api_key: str) -> list[float]:
        msg = "simulated google outage"
        raise RuntimeError(msg)

    monkeypatch.setattr(
        "quorum.services.embedding_service._google_embed_sync",
        _boom,
    )

    vector, source = await embed_text("fallback path", settings=None)

    assert source == "stub"
    assert vector == stub_embed("fallback path")
