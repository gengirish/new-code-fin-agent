"""Point-in-time (look-ahead) regression tests.

Every test here fails against the pre-fix code: technical data fetched three
months back from *today*, fundamentals serving a live company profile into a
past-dated run, and lesson retrieval ignoring the as-of date entirely.
Fully offline — yfinance and the repository layer are stubbed.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from quorum.ingestion.adapter import MarketDataAdapter, _stub_technical
from quorum.ingestion.base import SourceItem, SourceResult, utc_now
from quorum.ingestion.date_window import (
    in_window,
    is_stale_ohlcv,
    parse_as_of,
    to_utc,
    withhold_live_profile,
)
from quorum.services.memory_service import MemoryService

pytestmark = pytest.mark.unit

PAST = "2024-06-04"
PAST_DATE = date(2024, 6, 4)


def _history(end: date, periods: int = 90) -> pd.DataFrame:
    """A daily OHLCV frame ending on ``end``."""
    idx = pd.date_range(end=pd.Timestamp(end), periods=periods, freq="D")
    closes = [100 + (i % 7) * 2 + (i // 7) for i in range(periods)]
    return pd.DataFrame(
        {
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": [float(c) for c in closes],
            "Volume": [1_000_000 + i for i in range(periods)],
        },
        index=idx,
    )


class _FakeTicker:
    """Stand-in for yf.Ticker that honours the requested start/end window."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self._frame = frame
        self.calls: list[dict[str, object]] = []
        self.info_reads = 0

    def history(self, **kwargs: object) -> pd.DataFrame:
        self.calls.append(kwargs)
        return self._frame

    @property
    def info(self) -> dict[str, object]:
        self.info_reads += 1
        return {"beta": 1.2, "fiftyTwoWeekHigh": 999.0, "fiftyTwoWeekLow": 1.0}


# --------------------------------------------------------------------------- #
# date_window primitives
# --------------------------------------------------------------------------- #


def test_to_utc_assumes_naive_is_utc() -> None:
    naive = datetime(2024, 6, 4, 12, 0)
    assert to_utc(naive).tzinfo is UTC


def test_in_window_end_date_is_inclusive_but_next_day_is_not() -> None:
    start = datetime(2024, 6, 1, tzinfo=UTC)
    end = datetime(2024, 6, 4, tzinfo=UTC)
    assert in_window(datetime(2024, 6, 4, 23, 59, tzinfo=UTC), start, end) is True
    assert in_window(datetime(2024, 6, 5, 0, 0, tzinfo=UTC), start, end) is False
    assert in_window(datetime(2024, 5, 31, 23, 59, tzinfo=UTC), start, end) is False


def test_in_window_undated_item_dropped_for_past_window() -> None:
    start = datetime(2024, 6, 1, tzinfo=UTC)
    assert in_window(None, start, datetime(2024, 6, 4, tzinfo=UTC)) is False
    assert in_window(None, start, datetime.now(UTC)) is True


def test_parse_as_of_accepts_iso_date_and_datetime() -> None:
    assert parse_as_of("2024-06-04T13:00:00Z") == PAST_DATE
    assert parse_as_of(datetime(2024, 6, 4, 13, tzinfo=UTC)) == PAST_DATE
    assert parse_as_of(None) is None
    assert parse_as_of("not-a-date") is None


def test_is_stale_ohlcv_allows_holiday_slack_but_rejects_year_old() -> None:
    assert is_stale_ohlcv(date(2024, 5, 31), PAST_DATE) is False  # long weekend
    assert is_stale_ohlcv(date(2023, 6, 4), PAST_DATE) is True
    assert is_stale_ohlcv(None, PAST_DATE) is False


def test_withhold_live_profile_only_for_past_dates() -> None:
    assert withhold_live_profile(None, "AAPL") is None
    assert withhold_live_profile(date.today(), "AAPL") is None
    assert withhold_live_profile(date.today() + timedelta(days=1), "AAPL") is None
    notice = withhold_live_profile(PAST, "AAPL")
    assert notice is not None
    assert PAST in notice


# --------------------------------------------------------------------------- #
# Leak 1 — technical data must stop at the as-of date
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_technical_fetch_requests_window_ending_at_as_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    fake = _FakeTicker(_history(PAST_DATE))

    with patch("yfinance.Ticker", return_value=fake):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("aapl", PAST)

    assert fake.calls, "history() was never called"
    kwargs = fake.calls[0]
    assert "period" not in kwargs, "must not fetch a period relative to today"
    # yfinance end is exclusive, so the requested end is as_of + 1 day.
    assert kwargs["end"] == "2024-06-05"
    assert kwargs["start"] < PAST
    assert out["ohlcv"]


@pytest.mark.asyncio
async def test_technical_data_contains_no_bar_after_as_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    # A vendor that ignores the window and returns rows past the as-of date.
    leaky = _history(PAST_DATE + timedelta(days=30))
    fake = _FakeTicker(leaky)

    with patch("yfinance.Ticker", return_value=fake):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("aapl", PAST)

    bar_dates = [str(row["Date"])[:10] for row in out["ohlcv"]]
    assert bar_dates, "expected some bars on or before the as-of date"
    assert max(bar_dates) <= PAST, f"look-ahead bar leaked: {max(bar_dates)}"


@pytest.mark.asyncio
async def test_technical_past_run_does_not_read_live_ticker_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    fake = _FakeTicker(_history(PAST_DATE))

    with patch("yfinance.Ticker", return_value=fake):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("aapl", PAST)

    assert fake.info_reads == 0
    assert "yahoo_financial_gauge" not in out["indicators"]


@pytest.mark.asyncio
async def test_stale_vendor_frame_is_treated_as_no_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    stale = _history(PAST_DATE - timedelta(days=365))
    fake = _FakeTicker(stale)

    with patch("yfinance.Ticker", return_value=fake):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("aapl", PAST)

    assert out["ohlcv"] == []
    assert out["indicators"] == {}


@pytest.mark.asyncio
async def test_weekend_gap_does_not_trip_the_stale_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_INGESTION_STUB", "0")
    # as_of is a Sunday; newest bar is the preceding Friday.
    sunday = "2024-06-09"
    fake = _FakeTicker(_history(date(2024, 6, 7)))

    with patch("yfinance.Ticker", return_value=fake):
        adapter = MarketDataAdapter(cache=None)
        out = await adapter.get_technical_data("aapl", sunday)

    assert out["ohlcv"], "a weekend gap must not be treated as stale"


def test_stub_technical_bars_end_at_as_of() -> None:
    out = _stub_technical("AAPL", PAST)
    bar_dates = [row["Date"] for row in out["ohlcv"]]
    assert max(bar_dates) == PAST
    assert min(bar_dates) < PAST


# --------------------------------------------------------------------------- #
# Leak 2 — fundamentals must withhold the live profile for a past-dated run
# --------------------------------------------------------------------------- #


def _yahoo_live_quote() -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="yahoo:quote:AAPL",
                span="Yahoo Finance quote",
                content="AAPL last price 190 USD",
                metadata={
                    "ticker": "AAPL",
                    "price": 190.0,
                    "pe_ratio": 28.0,
                    "market_cap": 3_000_000_000_000,
                    "short_name": "Apple Inc.",
                    "sector": "Technology",
                    "fifty_two_week_high": 260.0,
                },
            )
        ],
        fetched_at=utc_now(),
        source_type="yahoo_finance",
        stub=False,
    )


def _sec_filings() -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref="sec:0001:10-K",
                span="10-K · filed 2024-01-05",
                content="Point-in-time filing",
                metadata={
                    "form_type": "10-K",
                    "filing_date": "2024-01-05",
                    "accession_number": "0001",
                },
            ),
            SourceItem(
                source_ref="sec:0002:10-Q",
                span="10-Q · filed 2024-08-01",
                content="Filed after the run date",
                metadata={
                    "form_type": "10-Q",
                    "filing_date": "2024-08-01",
                    "accession_number": "0002",
                },
            ),
        ],
        fetched_at=utc_now(),
        source_type="sec_edgar",
        stub=False,
    )


def _fundamentals_adapter() -> MarketDataAdapter:
    return MarketDataAdapter(
        cache=None,
        yahoo=MagicMock(fetch=AsyncMock(return_value=_yahoo_live_quote())),
        sec=MagicMock(fetch=AsyncMock(return_value=_sec_filings())),
    )


@pytest.mark.asyncio
async def test_past_dated_fundamentals_withholds_live_profile() -> None:
    out = await _fundamentals_adapter().get_fundamentals_data("aapl", date=PAST)

    assert out["live_profile_withheld"] is True
    assert PAST in out["notice"]
    assert out["valuation"]["market_cap"] is None
    assert out["valuation"]["pe_ratio"] is None
    assert out["valuation"]["fifty_two_week_high"] is None
    assert out["company_profile"]["name"] is None
    assert out["company_profile"]["sector"] is None
    assert out["real_time"]["price"] is None
    assert out["financials"]["yahoo_indicators"] == {}
    # Point-in-time SEC data survives; a filing after the run date does not.
    assert [f["filing_date"] for f in out["sec_filings"]["filings_10k"]] == ["2024-01-05"]
    assert out["sec_filings"]["filings_10q"] == []


@pytest.mark.asyncio
async def test_live_dated_fundamentals_keeps_profile() -> None:
    today = date.today().isoformat()
    out = await _fundamentals_adapter().get_fundamentals_data("aapl", date=today)

    assert out["live_profile_withheld"] is False
    assert "notice" not in out
    assert out["valuation"]["market_cap"] == 3_000_000_000_000
    assert out["company_profile"]["name"] == "Apple Inc."


@pytest.mark.asyncio
async def test_undated_fundamentals_defaults_to_live_behaviour() -> None:
    out = await _fundamentals_adapter().get_fundamentals_data("aapl")
    assert out["live_profile_withheld"] is False
    assert out["valuation"]["price"] == 190.0


# --------------------------------------------------------------------------- #
# Leak 3 — lesson retrieval must respect the as-of date
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_retrieve_relevant_lessons_threads_as_of_to_repository() -> None:
    service = MemoryService()
    repo = AsyncMock()
    repo.search_similar_with_scores.return_value = [(MagicMock(text="Known lesson."), 0.9)]
    service._lesson_repo = repo

    with patch(
        "quorum.services.memory_service.embed_text",
        new=AsyncMock(return_value=([0.0] * 8, "stub")),
    ):
        lessons = await service.retrieve_relevant_lessons(
            AsyncMock(), "org", "AAPL", as_of=PAST_DATE
        )

    assert lessons == ["Known lesson."]
    assert repo.search_similar_with_scores.await_args.kwargs["as_of"] == PAST_DATE


@pytest.mark.asyncio
async def test_retrieve_relevant_lessons_fallback_also_filters_by_as_of() -> None:
    service = MemoryService()
    repo = AsyncMock()
    repo.search_similar_with_scores.return_value = []
    repo.list_for_org.return_value = []
    service._lesson_repo = repo

    with patch(
        "quorum.services.memory_service.embed_text",
        new=AsyncMock(return_value=([0.0] * 8, "stub")),
    ):
        await service.retrieve_relevant_lessons(AsyncMock(), "org", "AAPL", as_of=PAST_DATE)

    assert repo.list_for_org.await_args.kwargs["as_of"] == PAST_DATE


@pytest.mark.asyncio
async def test_retrieve_relevant_lessons_live_run_passes_no_as_of() -> None:
    service = MemoryService()
    repo = AsyncMock()
    repo.search_similar_with_scores.return_value = [(MagicMock(text="Any lesson."), 0.9)]
    service._lesson_repo = repo

    with patch(
        "quorum.services.memory_service.embed_text",
        new=AsyncMock(return_value=([0.0] * 8, "stub")),
    ):
        await service.retrieve_relevant_lessons(AsyncMock(), "org", "AAPL")

    assert repo.search_similar_with_scores.await_args.kwargs["as_of"] is None


def test_known_by_filter_compiles_to_a_measured_at_bound() -> None:
    from quorum.repositories.lesson import known_by_filter

    sql = str(known_by_filter(PAST_DATE).compile(compile_kwargs={"literal_binds": False}))
    assert "outcomes" in sql
    assert "measured_at" in sql
    assert "created_at" not in sql


def _news_result(published: list[str]) -> SourceResult:
    return SourceResult(
        items=[
            SourceItem(
                source_ref=f"news-{i}",
                span=f"headline {i}",
                content=f"body {i}",
                metadata={"title": f"headline {i}", "published_at": stamp},
            )
            for i, stamp in enumerate(published)
        ],
        fetched_at=utc_now(),
    )


@pytest.mark.asyncio
async def test_past_dated_news_excludes_articles_published_after_the_as_of_date() -> None:
    """News sources fetch 'recent' items with no upper bound; the adapter must add one."""
    news = AsyncMock()
    news.fetch = AsyncMock(
        return_value=_news_result(
            [
                "2024-06-01T12:00:00+00:00",  # before as-of — keep
                "2024-06-04T09:00:00+00:00",  # on as-of — keep
                "2024-06-20T09:00:00+00:00",  # after as-of — leak
                "",  # undated — cannot prove it is not future
            ]
        )
    )
    adapter = MarketDataAdapter(cache=None, news=news)

    out = await adapter.get_news_data("aapl", date=PAST)

    titles = [a["title"] for a in out["articles"]]
    assert titles == ["headline 0", "headline 1"]
    assert out["macro_indicators"]["article_count"] == 2


@pytest.mark.asyncio
async def test_live_news_run_keeps_every_article_including_undated() -> None:
    """as_of=None must preserve today's behaviour exactly."""
    news = AsyncMock()
    news.fetch = AsyncMock(
        return_value=_news_result(["2024-06-01T12:00:00+00:00", ""]),
    )
    adapter = MarketDataAdapter(cache=None, news=news)

    out = await adapter.get_news_data("aapl", date=date.today().isoformat())

    assert len(out["articles"]) == 2


@pytest.mark.asyncio
async def test_past_dated_sentiment_excludes_later_social_posts() -> None:
    news = AsyncMock()
    news.fetch = AsyncMock(return_value=_news_result(["2024-06-01T12:00:00+00:00"]))
    social = AsyncMock()
    social.fetch = AsyncMock(
        return_value=SourceResult(
            items=[
                SourceItem(
                    source_ref="s-old",
                    span="old post",
                    content="old",
                    metadata={"platform": "reddit", "posted_at": "2024-06-02T00:00:00+00:00"},
                ),
                SourceItem(
                    source_ref="s-new",
                    span="new post",
                    content="new",
                    metadata={"platform": "reddit", "posted_at": "2024-07-02T00:00:00+00:00"},
                ),
            ],
            fetched_at=utc_now(),
        )
    )
    adapter = MarketDataAdapter(cache=None, news=news, social=social)

    out = await adapter.get_sentiment_data("aapl", date=PAST)

    refs = [p["source_ref"] for p in out["social_posts"]]
    assert refs == ["s-old"]
