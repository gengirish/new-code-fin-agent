"""Unit tests for flywheel outcome correctness — no database."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from quorum.services.embedding_service import EMBEDDING_DIM, stub_embed
from quorum.services.memory_service import (
    MemoryService,
    _build_lesson_text,
    _evaluate_correctness,
    _resolve_return,
    _stub_return,
)

pytestmark = pytest.mark.unit


class TestEvaluateCorrectness:
    def test_buy_positive_alpha_is_correct(self) -> None:
        assert _evaluate_correctness("buy", realized=0.12, benchmark=0.05) is True

    def test_buy_zero_alpha_is_incorrect(self) -> None:
        assert _evaluate_correctness("buy", realized=0.05, benchmark=0.05) is False

    def test_buy_negative_alpha_is_incorrect(self) -> None:
        assert _evaluate_correctness("buy", realized=0.02, benchmark=0.08) is False

    def test_overweight_positive_alpha_is_correct(self) -> None:
        assert _evaluate_correctness("overweight", realized=0.10, benchmark=0.04) is True

    def test_sell_negative_alpha_is_correct(self) -> None:
        assert _evaluate_correctness("sell", realized=-0.05, benchmark=0.02) is True

    def test_sell_positive_alpha_is_incorrect(self) -> None:
        assert _evaluate_correctness("sell", realized=0.10, benchmark=0.02) is False

    def test_underweight_negative_alpha_is_correct(self) -> None:
        assert _evaluate_correctness("underweight", realized=0.01, benchmark=0.06) is True

    def test_hold_small_alpha_is_correct(self) -> None:
        assert _evaluate_correctness("hold", realized=0.03, benchmark=0.02) is True

    def test_hold_large_alpha_is_incorrect(self) -> None:
        assert _evaluate_correctness("hold", realized=0.15, benchmark=0.02) is False


class TestResolveReturn:
    def test_uses_price_series_when_available(self) -> None:
        value, source = _resolve_return(0.08, "AAPL", "1m", kind="realized")
        assert value == 0.08
        assert source == "price_series"

    def test_falls_back_to_stub_when_missing(self) -> None:
        value, source = _resolve_return(None, "AAPL", "1m", kind="realized")
        assert source == "stub"
        assert value == _stub_return("AAPL", "1m", kind="realized")


class TestBuildLessonText:
    def test_stub_returns_prefix_when_source_is_stub(self) -> None:
        class FakeDecision:
            ticker = "AAPL"
            action = "buy"
            conviction = 0.7
            thesis_summary = "Growth thesis."

        class FakeOutcome:
            horizon = "1m"
            realized_return = 0.05
            benchmark_return = 0.02
            was_correct = True

        text = _build_lesson_text(
            FakeDecision(),
            [FakeOutcome()],
            returns_source="stub",
        )
        assert text.startswith("[STUB RETURNS]")

    def test_stub_prefix_when_no_outcomes(self) -> None:
        class FakeDecision:
            ticker = "AAPL"
            action = "hold"
            conviction = 0.5
            thesis_summary = "Wait and see."

        text = _build_lesson_text(FakeDecision(), [], returns_source="price_series")
        assert text.startswith("[STUB]")


class TestStubEmbedReexport:
    def test_memory_service_stub_embed_matches_embedding_service(self) -> None:
        text = "shared stub contract"
        from quorum.services.embedding_service import stub_embed as service_stub

        assert stub_embed(text) == service_stub(text)
        assert len(stub_embed(text)) == EMBEDDING_DIM


class TestHorizonDeltas:
    def test_market_data_horizons_match_memory_service(self) -> None:
        from quorum.repositories.market_data import OUTCOME_HORIZON_DAYS
        from quorum.services.memory_service import HORIZON_DELTAS

        for horizon, delta in HORIZON_DELTAS.items():
            assert OUTCOME_HORIZON_DAYS[horizon] == delta.days


@pytest.mark.asyncio
async def test_measure_outcomes_falls_back_to_stub_when_no_prices() -> None:
    from datetime import UTC, date, datetime
    from uuid import uuid4

    service = MemoryService()
    org_id = uuid4()
    decision_id = uuid4()

    mock_decision = AsyncMock()
    mock_decision.org_id = org_id
    mock_decision.ticker = "AAPL"
    mock_decision.action = "buy"
    mock_decision.decided_at = datetime(2024, 1, 1, tzinfo=UTC)

    mock_decision_repo = AsyncMock()
    mock_decision_repo.get_by_id.return_value = mock_decision

    mock_outcome_repo = AsyncMock()
    mock_outcome_repo.get_by_decision_and_horizon.return_value = None
    mock_outcome_repo.create.return_value = AsyncMock(id=uuid4())

    mock_market_repo = AsyncMock()
    mock_market_repo.compute_horizon_return.side_effect = [
        (None, date(2024, 1, 1), date(2024, 1, 8)),
        (None, date(2024, 1, 1), date(2024, 1, 8)),
        (None, date(2024, 1, 1), date(2024, 1, 31)),
        (None, date(2024, 1, 1), date(2024, 1, 31)),
        (None, date(2024, 1, 1), date(2024, 4, 1)),
        (None, date(2024, 1, 1), date(2024, 4, 1)),
    ]

    service._decision_repo = mock_decision_repo
    service._outcome_repo = mock_outcome_repo
    service._market_repo = mock_market_repo

    created = await service.measure_outcomes(AsyncMock(), org_id, decision_id)

    assert len(created) == 3
    first_call = mock_outcome_repo.create.await_args_list[0].kwargs
    expected_realized = _stub_return("AAPL", "1w", kind="realized")
    expected_benchmark = _stub_return("SPY", "1w", kind="benchmark")
    assert first_call["realized_return"] == expected_realized
    assert first_call["benchmark_return"] == expected_benchmark
    assert first_call["returns_source"] == "stub"


@pytest.mark.asyncio
async def test_measure_outcomes_uses_price_series_when_available() -> None:
    from datetime import UTC, date, datetime
    from uuid import uuid4

    service = MemoryService()
    org_id = uuid4()
    decision_id = uuid4()

    mock_decision = AsyncMock()
    mock_decision.org_id = org_id
    mock_decision.ticker = "AAPL"
    mock_decision.action = "buy"
    mock_decision.decided_at = datetime(2024, 1, 1, tzinfo=UTC)

    mock_decision_repo = AsyncMock()
    mock_decision_repo.get_by_id.return_value = mock_decision

    mock_outcome_repo = AsyncMock()
    mock_outcome_repo.get_by_decision_and_horizon.return_value = None
    mock_outcome_repo.create.return_value = AsyncMock(id=uuid4())

    mock_market_repo = AsyncMock()
    mock_market_repo.compute_horizon_return.side_effect = [
        (0.10, date(2024, 1, 1), date(2024, 1, 8)),
        (0.05, date(2024, 1, 1), date(2024, 1, 8)),
        (0.12, date(2024, 1, 1), date(2024, 1, 31)),
        (0.04, date(2024, 1, 1), date(2024, 1, 31)),
        (0.15, date(2024, 1, 1), date(2024, 4, 1)),
        (0.03, date(2024, 1, 1), date(2024, 4, 1)),
    ]

    service._decision_repo = mock_decision_repo
    service._outcome_repo = mock_outcome_repo
    service._market_repo = mock_market_repo

    created = await service.measure_outcomes(AsyncMock(), org_id, decision_id)

    assert len(created) == 3
    assert mock_outcome_repo.create.await_count == 3
    first_call = mock_outcome_repo.create.await_args_list[0].kwargs
    assert first_call["realized_return"] == 0.10
    assert first_call["benchmark_return"] == 0.05
    assert first_call["was_correct"] is True
    assert first_call["returns_source"] == "price_series"


@pytest.mark.asyncio
async def test_retrieve_relevant_lessons_uses_embedding_service() -> None:
    service = MemoryService()
    fake_embedding = stub_embed("AAPL investment thesis lessons")

    with patch(
        "quorum.services.memory_service.embed_text",
        new=AsyncMock(return_value=(fake_embedding, "stub")),
    ) as mock_embed:
        mock_lesson_repo = AsyncMock()
        mock_lesson_repo.search_similar_with_scores.return_value = [
            (AsyncMock(text="Prior AAPL lesson."), 0.92),
        ]
        service._lesson_repo = mock_lesson_repo

        lessons = await service.retrieve_relevant_lessons(AsyncMock(), "org", "AAPL")

        mock_embed.assert_awaited_once()
        mock_lesson_repo.search_similar_with_scores.assert_awaited_once()
        assert lessons == ["Prior AAPL lesson."]


@pytest.mark.asyncio
async def test_generate_lesson_uses_embedding_service() -> None:
    service = MemoryService()
    fake_embedding = stub_embed("lesson text")

    with patch(
        "quorum.services.memory_service.embed_text",
        new=AsyncMock(return_value=(fake_embedding, "stub")),
    ) as mock_embed:
        mock_decision = AsyncMock()
        mock_decision.org_id = "org"
        mock_decision.ticker = "AAPL"
        mock_decision.action = "buy"
        mock_decision.conviction = 0.7
        mock_decision.thesis_summary = "Growth."

        mock_lesson_repo = AsyncMock()
        mock_lesson_repo.get_by_decision.return_value = None
        mock_lesson_repo.create.return_value = AsyncMock(id="lesson-id")

        mock_decision_repo = AsyncMock()
        mock_decision_repo.get_by_id.return_value = mock_decision

        mock_outcome_repo = AsyncMock()
        mock_outcome_repo.list_by_decision.return_value = []

        mock_market_repo = AsyncMock()
        mock_market_repo.has_price_data.return_value = False

        service._lesson_repo = mock_lesson_repo
        service._decision_repo = mock_decision_repo
        service._outcome_repo = mock_outcome_repo
        service._market_repo = mock_market_repo

        lesson_id = await service.generate_lesson(AsyncMock(), "org", "decision-id")

        assert lesson_id == "lesson-id"
        mock_embed.assert_awaited_once()
        create_kwargs = mock_lesson_repo.create.await_args.kwargs
        assert create_kwargs["embedding"] == fake_embedding
        assert create_kwargs["embedding_source"] == "stub"
