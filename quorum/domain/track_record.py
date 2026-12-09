"""Forward track record: frozen universe, weekly rotation, tamper-evident hash chain.

Pure and stdlib-only. Persistence lives in ``repositories/track_record.py``; orchestration in
``services/track_record_service.py``. The definitions here are pre-registered in
``docs/TRACK_RECORD.md``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

UNIVERSE_PATH = (
    Path(__file__).resolve().parents[1] / "evals" / "golden" / "track_record_universe.json"
)
GENESIS_HASH = "0" * 64
FINALIZATION_SOURCE = "track_record_auto"
SLICES = 4


@dataclass(frozen=True)
class Universe:
    version: str
    epoch_monday: date
    tickers: tuple[tuple[str, str], ...]  # (ticker, sector), sorted by (sector, ticker)

    def slice_index_of(self, ticker: str) -> int:
        for rank, (symbol, _sector) in enumerate(self.tickers):
            if symbol == ticker.upper():
                return rank % SLICES
        msg = f"{ticker} is not in universe {self.version}"
        raise KeyError(msg)


def parse_universe(doc: Mapping[str, Any]) -> Universe:
    rows = sorted(
        ((str(r["ticker"]).upper(), str(r["sector"])) for r in doc["tickers"]),
        key=lambda r: (r[1], r[0]),
    )
    symbols = [t for t, _ in rows]
    if len(set(symbols)) != len(symbols):
        raise ValueError("universe contains duplicate tickers")
    if len(rows) % SLICES:
        raise ValueError(f"universe size {len(rows)} is not divisible by {SLICES}")
    epoch = date.fromisoformat(doc["rotation"]["epoch_monday"])
    if epoch.weekday() != 0:
        raise ValueError("rotation.epoch_monday must be a Monday")
    return Universe(version=str(doc["version"]), epoch_monday=epoch, tickers=tuple(rows))


@lru_cache(maxsize=1)
def load_universe() -> Universe:
    return parse_universe(json.loads(UNIVERSE_PATH.read_text(encoding="utf-8")))


def week_start(day: date) -> date:
    """Monday of the ISO week containing ``day``."""
    return day - timedelta(days=day.weekday())


def week_slice(day: date, universe: Universe) -> int:
    """Which of the 4 slices runs in the ISO week containing ``day``."""
    weeks = (week_start(day) - universe.epoch_monday).days // 7
    return weeks % SLICES


def tickers_for_week(day: date, universe: Universe | None = None) -> list[str]:
    """The 25 tickers scheduled for the ISO week containing ``day`` (stable order)."""
    uni = universe or load_universe()
    index = week_slice(day, uni)
    return [sym for rank, (sym, _) in enumerate(uni.tickers) if rank % SLICES == index]


def batch_id_for(day: date) -> str:
    """Batch label for the ISO week containing ``day``, e.g. ``2026-W50``."""
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


# --- hash chain -------------------------------------------------------------------


def canonical_json(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def entry_payload(
    *,
    seq: int,
    batch_id: str,
    decision_id: str,
    ticker: str,
    rating: str,
    p_outperform: float | None,
    decided_at: datetime,
    model_routes: Mapping[str, Any],
    universe_version: str,
    finalization_source: str,
) -> dict[str, Any]:
    """The exact fields covered by ``entry_hash``. Keep stable: it is the public format."""
    return {
        "seq": seq,
        "batch_id": batch_id,
        "decision_id": decision_id,
        "ticker": ticker,
        "rating": rating,
        "p_outperform": None if p_outperform is None else round(float(p_outperform), 6),
        "decided_at": decided_at.astimezone(UTC).isoformat(),
        "model_routes": dict(model_routes),
        "universe_version": universe_version,
        "finalization_source": finalization_source,
    }


def compute_entry_hash(prev_hash: str, payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(f"{prev_hash}\n{canonical_json(payload)}".encode()).hexdigest()


def compute_batch_digest(prev_digest: str, summary: Mapping[str, Any]) -> str:
    return hashlib.sha256(f"{prev_digest}\n{canonical_json(summary)}".encode()).hexdigest()


def batch_summary(
    *,
    batch_id: str,
    universe_version: str,
    first_seq: int | None,
    last_seq: int | None,
    entry_count: int,
    head_hash: str,
) -> dict[str, Any]:
    return {
        "batch_id": batch_id,
        "universe_version": universe_version,
        "first_seq": first_seq,
        "last_seq": last_seq,
        "entry_count": entry_count,
        "head_hash": head_hash,
    }


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    checked: int
    head_hash: str
    bad_seq: int | None = None
    reason: str | None = None


def verify_chain(entries: Sequence[Mapping[str, Any]]) -> VerifyResult:
    """Recompute a chain from its public form.

    Each entry mapping needs the payload fields (see ``entry_payload``) plus ``prev_hash``
    and ``entry_hash``. Entries must be ordered by ``seq``; ``seq`` must start at 1 and be
    contiguous, ``prev_hash`` must equal the previous ``entry_hash`` (genesis for the
    first), and ``entry_hash`` must equal the recomputed SHA-256.
    """
    prev = GENESIS_HASH
    for index, row in enumerate(entries, start=1):
        seq = row.get("seq")
        if seq != index:
            return VerifyResult(False, index - 1, prev, seq, f"expected seq {index}")
        if row.get("prev_hash") != prev:
            return VerifyResult(False, index - 1, prev, seq, "prev_hash does not link")
        payload = {k: row[k] for k in _PAYLOAD_KEYS}
        if compute_entry_hash(prev, payload) != row.get("entry_hash"):
            return VerifyResult(False, index - 1, prev, seq, "entry_hash mismatch")
        prev = str(row["entry_hash"])
    return VerifyResult(True, len(entries), prev)


def verify_batches(
    batches: Sequence[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]]
) -> VerifyResult:
    """Check every batch digest, and that each batch's head matches the entry chain."""
    by_seq = {row["seq"]: row for row in entries}
    prev = GENESIS_HASH
    for index, batch in enumerate(batches, start=1):
        last_seq = batch.get("last_seq")
        if batch.get("prev_digest") != prev:
            return VerifyResult(False, index - 1, prev, last_seq, "prev_digest does not link")
        if last_seq is not None and by_seq.get(last_seq, {}).get("entry_hash") != batch.get(
            "head_hash"
        ):
            return VerifyResult(False, index - 1, prev, last_seq, "head_hash not in chain")
        summary = batch_summary(
            batch_id=batch["batch_id"],
            universe_version=batch["universe_version"],
            first_seq=batch.get("first_seq"),
            last_seq=last_seq,
            entry_count=batch["entry_count"],
            head_hash=batch["head_hash"],
        )
        if compute_batch_digest(prev, summary) != batch.get("digest"):
            return VerifyResult(False, index - 1, prev, last_seq, "digest mismatch")
        prev = str(batch["digest"])
    return VerifyResult(True, len(batches), prev)


_PAYLOAD_KEYS = (
    "seq",
    "batch_id",
    "decision_id",
    "ticker",
    "rating",
    "p_outperform",
    "decided_at",
    "model_routes",
    "universe_version",
    "finalization_source",
)
