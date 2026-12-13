# Phase 1: scoring correctness (D1, D13)

Branch `fix/qa-demo-2026-12-10`. No migrations, no prod reads, no prod writes.

## What changed

| Commit | Change |
|---|---|
| f4e7cd1 | Ingestion keeps only finite OHLCV values; price lookups skip NaN/inf closes; `compute_return` returns `None` for non-finite results. |
| 7dbed5e | `quorum/domain/outcome_scoring.py`: missing/NaN benchmark or return, or stub data, gives UNSCORED. UNSCORED is excluded from hit rate, rolling 30d and the outcomes denominator. `OutcomeMeasurement` (`allow_inf_nan=False`) stops NaN being persisted. Hold rule unchanged (abs(alpha) <= 2%). |
| 55e87cc | Horizons sort by duration (1w < 1m < 3m), not as strings. |
| 66d57d2 | `.NS` benchmarks against `^NSEI` and `.BO` against `^BSESN`; price ingest uses `benchmark_for` instead of a hardcoded SPY. |
| a385fb3 | Frontend: zod schemas at the journal API boundary; an "Unscored: No benchmark data" badge with "—" for missing values; stats over scored outcomes only; dates in IST as DD/MM/YYYY. |
| e543598 | `scripts/recompute_outcomes.py`: dry run by default (READ ONLY transaction). `--apply` repairs only NaN rows, or stub rows that now have price data, and audits each change. |

Existing NaN rows show as UNSCORED at read time, so the fix needs no backfill.
The recompute script is optional cleanup.

## Root cause of the NaN benchmark

yfinance returns NaN for missing bars. The ingest check `row.get("Close") is not None`
let NaN through, and Postgres `float8` stores it. Any return computed from it was NaN,
`NaN > x` is False, and a buy was then scored MISS. TATASTEEL's +10.0% realized
return is itself the stub value (`_stub_return("TATASTEEL", "1w")`), so that outcome
is now UNSCORED (stub) either way.

A bare `TATASTEEL` with no exchange suffix still maps to SPY. The fix for that is D10.

## Local dry run (local dev DB, not prod)

| View | Hit rate | Correct / scored | Outcomes |
|---|---|---|---|
| legacy (old rule) | 54.4% | 74 / 136 | 136 |
| read time (fixed API, no writes) | 100% | 71 / 71 | 136 |
| after `--apply` | 100% | 71 / 71 | 136 |

53 orgs; 27 rows would be repaired, and 87 rows that differ but hold real
measurements are kept. Local data is mostly seeded test rows, so read these
numbers as a check that the script works, not as a forecast for prod.

## Scripts and tests added (keep)

- `scripts/audit_outcomes.py`, `scripts/recompute_outcomes.py`
- `frontend/scripts/qa-journal-screenshots.ts`, `docs/qa-demo-2026-12-10/screenshots/d1-*`
- `tests/test_outcome_scoring_unit.py`, `tests/test_journal_unscored.py`,
  `tests/test_market_data_nan_closes.py`, `tests/test_recompute_outcomes.py`,
  `tests/test_audit_outcomes_script.py`, `tests/test_qa_demo_repro.py`
- `frontend/tests/unit/journal-outcomes.test.ts`, `frontend/e2e/specs/journal-unscored.spec.ts`,
  `frontend/e2e/fixtures/journal-unscored.ts`
