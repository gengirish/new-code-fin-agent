"""QA D6: step timestamps are the step's own completed_at, serialised as UTC."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

from quorum.api.v1.analysis import RunTimelineEventResponse
from quorum.domain.timestamps import iso_utc

IST = timezone(timedelta(hours=5, minutes=30))


def test_iso_utc_normalises_to_utc() -> None:
    aware = datetime(2026, 12, 9, 7, 30, tzinfo=IST)
    assert iso_utc(aware) == "2026-12-09T02:00:00+00:00"


def test_iso_utc_treats_naive_as_utc() -> None:
    assert iso_utc(datetime(2026, 12, 9, 2, 0)) == "2026-12-09T02:00:00+00:00"


def test_iso_utc_rejects_missing_and_date_only_values() -> None:
    # A date-only value used to surface as 00:00 UTC = 05:30 IST. It must read as unknown.
    assert iso_utc(None) is None
    assert iso_utc(date(2026, 12, 9)) is None
    assert iso_utc("2026-12-09") is None


def test_timeline_response_carries_completed_at() -> None:
    event = RunTimelineEventResponse.model_validate(
        {
            "type": "agent_step",
            "agent": "news_analyst",
            "step_order": 3,
            "completed_at": "2026-12-09T02:00:03+00:00",
        }
    )
    assert event.completed_at == datetime(2026, 12, 9, 2, 0, 3, tzinfo=UTC)
    assert '"completed_at":"2026-12-09T02:00:03Z"' in event.model_dump_json()
