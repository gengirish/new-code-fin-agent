"""Track record: universe, rotation, hash chain, scoring aggregate, job gating."""

from __future__ import annotations

import copy
import json
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from quorum.config import get_settings
from quorum.domain.track_record import (
    GENESIS_HASH,
    SLICES,
    batch_id_for,
    batch_summary,
    compute_batch_digest,
    compute_entry_hash,
    entry_payload,
    load_universe,
    tickers_for_week,
    verify_batches,
    verify_chain,
)
from quorum.repositories.track_record import ScoringRow, TrackRecordRepository
from quorum.services.track_record_scoring import build_snapshot
from quorum.services.track_record_service import TrackRecordService, llm_routes_for_run

pytestmark = pytest.mark.unit

_PANEL_SECTORS = {
    "Information Technology",
    "Financials",
    "Health Care",
    "Energy",
    "Consumer Staples",
    "Consumer Discretionary",
    "Industrials",
    "Utilities",
}
_LLM_KEYS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_API_KEY_BACKUP",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "NIM_API_KEY",
    "QUORUM_LLM_STUB",
    "QUORUM_INGESTION_STUB",
)


# --- universe and rotation -----------------------------------------------------------
def test_universe_is_100_tickers_over_the_8_panel_sectors() -> None:
    universe = load_universe()
    assert len(universe.tickers) == 100
    assert len({t for t, _ in universe.tickers}) == 100
    assert {s for _, s in universe.tickers} == _PANEL_SECTORS
    assert universe.version == "1.0.0"


def test_universe_covers_the_phase3_panel() -> None:
    from scripts.phase3_harness.panel import DEFAULT_PANEL

    universe = dict(load_universe().tickers)
    for ticker, sector in DEFAULT_PANEL:
        assert universe[ticker] == sector


def test_each_ticker_runs_exactly_once_every_four_weeks() -> None:
    universe = load_universe()
    # Spans the 2026 -> 2027 ISO year boundary.
    start = date(2026, 12, 7)
    for offset in range(0, 12):
        window = [start + timedelta(weeks=offset + i) for i in range(SLICES)]
        seen = Counter(t for day in window for t in tickers_for_week(day, universe))
        assert set(seen) == {t for t, _ in universe.tickers}
        assert set(seen.values()) == {1}


def test_weekly_slice_is_25_sector_balanced_and_deterministic() -> None:
    universe = load_universe()
    sector_of = dict(universe.tickers)
    sector_totals = Counter(sector_of.values())
    for week in range(4):
        day = date(2026, 12, 7) + timedelta(weeks=week)
        slice_ = tickers_for_week(day, universe)
        assert len(slice_) == 25
        assert slice_ == tickers_for_week(day + timedelta(days=4), universe)  # same ISO week
        for sector, count in Counter(sector_of[t] for t in slice_).items():
            assert abs(count - sector_totals[sector] / 4) <= 1


def test_batch_id_uses_iso_week() -> None:
    assert batch_id_for(date(2026, 12, 9)) == "2026-W50"
    assert batch_id_for(date(2027, 1, 1)) == "2026-W53"


# --- hash chain ----------------------------------------------------------------------
def _chain(n: int = 5) -> list[dict]:
    rows: list[dict] = []
    prev = GENESIS_HASH
    decided = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    for seq in range(1, n + 1):
        payload = entry_payload(
            seq=seq,
            batch_id="2026-W50",
            decision_id=str(uuid4()),
            ticker=f"T{seq}",
            rating="buy",
            p_outperform=0.6 + seq / 100,
            decided_at=decided + timedelta(minutes=seq),
            model_routes={"source": "static_tier_map"},
            universe_version="1.0.0",
            finalization_source="track_record_auto",
        )
        entry_hash = compute_entry_hash(prev, payload)
        rows.append({**payload, "prev_hash": prev, "entry_hash": entry_hash})
        prev = entry_hash
    return rows


def test_intact_chain_verifies() -> None:
    result = verify_chain(_chain())
    assert result.ok
    assert result.checked == 5


@pytest.mark.parametrize(
    ("field", "value"),
    [("p_outperform", 0.99), ("rating", "sell"), ("ticker", "EVIL"), ("decided_at", "2020-01-01")],
)
def test_editing_any_covered_field_is_detected(field: str, value: object) -> None:
    rows = _chain()
    rows[2][field] = value
    result = verify_chain(rows)
    assert not result.ok
    assert result.bad_seq == 3
    assert result.reason == "entry_hash mismatch"


def test_deleting_or_reordering_entries_is_detected() -> None:
    rows = _chain()
    assert not verify_chain(rows[:2] + rows[3:]).ok
    assert not verify_chain([rows[1], rows[0], *rows[2:]]).ok


def test_rewriting_an_entry_and_its_hash_breaks_the_next_link() -> None:
    rows = _chain()
    rows[1]["p_outperform"] = 0.01
    covered = {k: v for k, v in rows[1].items() if k not in ("prev_hash", "entry_hash")}
    rows[1]["entry_hash"] = compute_entry_hash(rows[1]["prev_hash"], covered)
    result = verify_chain(rows)
    assert not result.ok
    assert result.bad_seq == 3
    assert result.reason == "prev_hash does not link"


def _batches(rows: list[dict]) -> list[dict]:
    summary = batch_summary(
        batch_id="2026-W50",
        universe_version="1.0.0",
        first_seq=1,
        last_seq=len(rows),
        entry_count=len(rows),
        head_hash=rows[-1]["entry_hash"],
    )
    digest = compute_batch_digest(GENESIS_HASH, summary)
    return [{**summary, "seq": 1, "prev_digest": GENESIS_HASH, "digest": digest}]


def test_batch_digest_verifies_and_detects_tampering() -> None:
    rows = _chain()
    batches = _batches(rows)
    assert verify_batches(batches, rows).ok
    tampered = copy.deepcopy(batches)
    tampered[0]["entry_count"] = 99
    assert not verify_batches(tampered, rows).ok
    forged = copy.deepcopy(rows)
    forged[-1]["entry_hash"] = "f" * 64
    assert not verify_batches(batches, forged).ok


def test_exported_jsonl_round_trips_through_the_offline_verifier(tmp_path) -> None:
    from scripts.track_record_export import _write_jsonl, verify_dir

    rows = _chain()
    _write_jsonl(tmp_path / "entries.jsonl", rows)
    _write_jsonl(tmp_path / "batches.jsonl", _batches(rows))
    assert verify_dir(tmp_path) == 0
    lines = (tmp_path / "entries.jsonl").read_text().splitlines()
    edited = json.loads(lines[1])
    edited["p_outperform"] = 0.02
    lines[1] = json.dumps(edited)
    (tmp_path / "entries.jsonl").write_text("\n".join(lines) + "\n")
    assert verify_dir(tmp_path) == 1


# --- append-only at the repository ---------------------------------------------------
def test_repository_exposes_no_update_or_delete() -> None:
    forbidden = ("update", "delete", "remove", "truncate", "merge", "upsert")
    names = [n for n in dir(TrackRecordRepository) if not n.startswith("_")]
    assert not [n for n in names if any(word in n for word in forbidden)]


# --- model routes --------------------------------------------------------------------
def test_routes_prefer_the_recorded_run_routes_and_fall_back_to_static() -> None:
    recorded = {"llm_routes": {"portfolio_manager": "anthropic:claude-sonnet-5"}}
    assert llm_routes_for_run(recorded) == {
        "source": "run_config",
        "routes": recorded["llm_routes"],
    }
    fallback = llm_routes_for_run({})
    assert fallback["source"] == "static_tier_map"
    assert set(fallback["tiers"]) == {"fast", "standard", "premium"}


# --- scoring aggregate ---------------------------------------------------------------
def _row(
    p, realized, bench, *, mode="live", horizon="3m", source="price_series", rating="buy", n=0
):
    return ScoringRow(
        decision_id=uuid4(),
        ticker=f"T{n}",
        rating=rating,
        p_outperform=p,
        run_mode=mode,
        horizon=horizon,
        realized_return=realized,
        benchmark_return=bench,
        was_correct=(realized - bench) > 0 if rating == "buy" else abs(realized - bench) <= 0.02,
        returns_source=source,
        measured_at=datetime(2027, 3, 1, tzinfo=UTC),
    )


NOW = datetime(2027, 3, 2, tzinfo=UTC)


def test_snapshot_math_baselines_and_ci_shape() -> None:
    rows = [
        _row(0.9, 0.10, 0.02, n=1),  # outperform, p high: good
        _row(0.2, -0.05, 0.01, n=2),  # underperform, p low: good
        _row(0.6, -0.02, 0.00, n=3),  # miss
        _row(0.5, 0.03, 0.01, n=4),  # outperform at 0.5
    ]
    snap = build_snapshot(rows * 5, computed_at=NOW)
    block = snap["horizons"]["3m"]
    assert snap["sample_size"] == 20 == block["n"]
    metrics = block["metrics"]
    # (0.01 + 0.04 + 0.36 + 0.25) / 4
    assert metrics["brier"] == pytest.approx(0.165)
    assert metrics["accuracy"] == pytest.approx(0.75)
    assert metrics["base_rate_outperform"] == pytest.approx(0.5)
    low, high = metrics["brier_ci95"]
    assert low <= metrics["brier"] <= high
    assert metrics["brier_minus_always_half"] == pytest.approx(0.165 - 0.25)
    baselines = block["baselines"]
    assert baselines["always_0_5"]["brier"] == 0.25
    assert baselines["always_outperform_accuracy"] == pytest.approx(0.5)
    # |alpha| <= 2% on rows 1? no (8%), 2? no (6%), 3 yes (2%), 4 yes (2%)
    assert baselines["always_hold_rating_accuracy"] == pytest.approx(0.5)
    assert snap["data_as_of"] == "2027-03-01T00:00:00+00:00"


def test_snapshot_excludes_stub_runs_stub_outcomes_and_missing_forecasts() -> None:
    live = [_row(0.7, 0.05, 0.0, n=i) for i in range(3)]
    junk = [
        _row(0.9, 0.05, 0.0, mode="stub", n=10),
        _row(0.9, 0.05, 0.0, mode="degraded", n=11),
        _row(0.9, 0.05, 0.0, source="stub", n=12),
        _row(None, 0.05, 0.0, n=13),
    ]
    block = build_snapshot(live + junk, computed_at=NOW)["horizons"]["3m"]
    assert block["n"] == 3
    assert block["exclusions"]["stub_or_degraded_run"] == 2
    assert block["exclusions"]["stub_outcome"] == 1
    assert block["exclusions"]["no_forecast"] == 1
    assert block["metrics"]["brier"] == pytest.approx(0.09)


def test_snapshot_with_nothing_matured_is_empty_not_fabricated() -> None:
    snap = build_snapshot([_row(0.7, 0.05, 0.0, mode="stub")], computed_at=NOW)
    assert snap["sample_size"] == 0
    assert snap["horizons"]["3m"]["metrics"] is None
    assert snap["data_as_of"] is None
    assert build_snapshot([], computed_at=NOW)["decisions_in_record"] == 0


def test_snapshot_reports_both_horizons_separately() -> None:
    rows = [_row(0.7, 0.05, 0.0, horizon="1m", n=1), _row(0.7, -0.05, 0.0, horizon="3m", n=1)]
    snap = build_snapshot(rows, computed_at=NOW)
    assert snap["horizons"]["1m"]["n"] == 1
    assert snap["horizons"]["3m"]["n"] == 1
    assert snap["horizons"]["1m"]["metrics"]["brier"] == pytest.approx(0.09)
    assert snap["horizons"]["3m"]["metrics"]["brier"] == pytest.approx(0.49)


# --- the weekly job never records stub runs ------------------------------------------
@pytest.fixture
def clean_llm_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in _LLM_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TRACK_RECORD_ORG_ID", str(uuid4()))
    get_settings.cache_clear()
    return monkeypatch


def test_preflight_requires_org_and_live_keys(
    clean_llm_env: pytest.MonkeyPatch,
) -> None:
    ok, reason = TrackRecordService(settings=get_settings()).preflight()
    assert not ok
    assert "LLM keys missing" in reason

    clean_llm_env.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert TrackRecordService(settings=get_settings()).preflight() == (True, "")

    clean_llm_env.setenv("QUORUM_LLM_STUB", "1")
    assert not TrackRecordService(settings=get_settings()).preflight()[0]

    clean_llm_env.delenv("QUORUM_LLM_STUB")
    clean_llm_env.setenv("QUORUM_INGESTION_STUB", "1")
    assert not TrackRecordService(settings=get_settings()).preflight()[0]

    clean_llm_env.delenv("QUORUM_INGESTION_STUB")
    clean_llm_env.delenv("TRACK_RECORD_ORG_ID")
    get_settings.cache_clear()
    assert "TRACK_RECORD_ORG_ID" in TrackRecordService(settings=get_settings()).preflight()[1]


@pytest.mark.asyncio
async def test_weekly_job_skips_without_llm_keys(
    clean_llm_env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from quorum.workers.track_record_tasks import track_record_weekly_task

    with caplog.at_level("WARNING"):
        result = await track_record_weekly_task({})
    assert result["status"] == "skipped"
    assert "LLM keys missing" in result["reason"]
    assert "skipped" in caplog.text


@pytest.mark.asyncio
async def test_weekly_job_skips_when_org_is_unconfigured(
    clean_llm_env: pytest.MonkeyPatch,
) -> None:
    from quorum.workers.track_record_tasks import track_record_score_task, track_record_weekly_task

    clean_llm_env.delenv("TRACK_RECORD_ORG_ID")
    get_settings.cache_clear()
    assert (await track_record_weekly_task({}))["status"] == "skipped"
    assert (await track_record_score_task({}))["status"] == "skipped"


def test_weekly_and_nightly_jobs_are_scheduled() -> None:
    from quorum.workers.settings import WorkerSettings

    names = {job.name for job in WorkerSettings.cron_jobs}
    assert {"cron:track_record_weekly_task", "cron:track_record_score_task"} <= names
    weekly = next(j for j in WorkerSettings.cron_jobs if "weekly" in j.name)
    assert weekly.weekday in ("mon", 0)
    registered = {
        getattr(f, "name", getattr(f, "__qualname__", "")) for f in WorkerSettings.functions
    }
    assert {"track_record_weekly_task", "track_record_score_task"} <= registered
