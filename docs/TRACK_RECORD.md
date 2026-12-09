# Forward track record: pre-registration

Implements sections 4.2 and 4.3 of [COMPETITIVE_STRATEGY_PLAN.md](COMPETITIVE_STRATEGY_PLAN.md).
**This document is the pre-registration.** The definitions below are fixed before any
matured outcome exists. Changing a definition requires a new version of this file, a new
commit, and an explicit note on any page that quotes the numbers. The commit hash of this
file is the pre-registration hash.

Not investment advice. This measures forecast accuracy of a research tool; it is not a
portfolio, a P&L, or a recommendation.

## What is forecast

The Portfolio Manager emits `p_outperform`: the probability, in `[0, 1]`, that the ticker
**beats its benchmark** over the **3-month horizon** (`3m` in `memory_service.HORIZON_DELTAS`,
90 calendar days). The benchmark is `benchmark_for(ticker)` (SPY by default), the same symbol
the outcome job stores in `outcomes.benchmark_symbol`.

- **Label** `y = 1` if `outcome.realized_return > outcome.benchmark_return` at the horizon,
  else `0` (strictly greater; a tie is `0`).
- `1m` is reported as a secondary horizon with the same definition. 5-day results are not
  reported.
- `p_outperform` is validated in `quorum/domain/rating.py`: values outside `[0.01, 0.99]` are
  clamped and flagged `clamped`; a value on the wrong side of 0.5 for its rating (BUY or
  OVERWEIGHT below 0.5, SELL or UNDERWEIGHT above it, HOLD further than 0.2 from it) is kept
  as emitted and flagged `inconsistent_with_rating`; a missing or non-finite value is stored
  as NULL and flagged. Nothing is invented. Flags persist on `decisions.p_outperform_flags`.
- Raw `p_outperform` is scored. Recalibration (plan 4.5) is a separate, later, versioned layer
  and is never mixed into these numbers.

## What is run

- **Universe:** `quorum/evals/golden/track_record_universe.json`, version `1.0.0`. 100 S&P 500
  names stratified across the 8 sectors of the Phase III panel (information technology 16,
  financials 14, health care 14, industrials 12, consumer discretionary 12, consumer staples
  12, energy 10, utilities 10). Frozen. Membership reflects the authors' knowledge on the
  freeze date and was not checked against a live index feed. Any change means a new version.
- **Cadence:** a weekly job (Monday 04:00 UTC) runs the full analysis graph on a 25-ticker
  slice. Tickers are sorted by `(sector, ticker)`; slice = `rank % 4`; the week's slice is
  `(weeks since 2026-01-05) % 4`. Every ticker is therefore analysed exactly once every four
  ISO weeks.
- **Where:** a dedicated internal organisation, `TRACK_RECORD_ORG_ID`. Created by
  `scripts/track_record_setup.py`, never by an endpoint.
- **Live only:** the job refuses to run when LLM keys are missing or a stub flag is set, and
  logs the skip. A run whose final mode is not `live` is not entered in the record.
- **Auto-finalize:** the graph normally pauses before the PM node for human review. For
  track-record runs only, and only inside the track-record organisation, the PM node runs
  without human approval. The decision stores `finalization_source = "track_record_auto"`
  and the audit log says so. Elsewhere the PM step still requires a human.

## Tamper-evident log

Table `track_record_entries` is append-only (repository exposes no update or delete; database
triggers reject `UPDATE`, `DELETE` and `TRUNCATE`). Each row carries
`seq, batch_id, decision_id, ticker, rating, p_outperform, decided_at, model_routes,
universe_version, finalization_source, prev_hash, entry_hash`.

```
payload    = canonical JSON (sorted keys, no spaces, ASCII) of the fields above except the hashes
entry_hash = SHA-256( prev_hash + "\n" + payload )         prev_hash of seq 1 = 64 zeros
```

`p_outperform` is rounded to 6 decimals and `decided_at` is UTC ISO-8601 before hashing.
`model_routes` is the per-run record `run.config["llm_routes"]` when present, otherwise the
static tier-to-model mapping in `llm_tiers.py` (marked `"source": "static_tier_map"`).

Each weekly run ends with a sealed batch in `track_record_batches`:

```
summary      = {batch_id, universe_version, first_seq, last_seq, entry_count, head_hash}
digest       = SHA-256( prev_digest + "\n" + canonical JSON(summary) )
```

Publishing the batch digests (for example in a public Git repository, or timestamped with
OpenTimestamps) makes any later rewrite of history detectable. **Nothing is published
automatically; publishing is a pending decision.**

### Verify

```bash
python scripts/track_record_export.py --out build/track_record      # entries.jsonl + batches.jsonl
python scripts/track_record_export.py --verify-file build/track_record   # offline, no database
```

Verification checks that `seq` is contiguous from 1, every `prev_hash` equals the previous
`entry_hash`, every `entry_hash` recomputes, every batch `head_hash` is an entry in the
chain, and every batch `digest` recomputes. A third party needs only the JSONL files and the
definitions above. Anyone with database superuser access can disable the triggers; the hash
chain, and the published digests, are what detect that.

## What is scored

Computed nightly by `quorum/services/track_record_scoring.py` into `track_record_snapshots`,
using the shared math in `quorum/domain/calibration.py` (the same functions the Phase III
harness uses).

- **Included:** decisions in the track-record org with a non-NULL `p_outperform`, run mode
  `live`, whose outcome at the horizon has `returns_source = "price_series"`.
- **Excluded:** stub or degraded runs, stub-sourced outcomes, decisions with no forecast.
  Exclusion counts are reported next to the metrics.
- **Metrics, per horizon (`1m`, `3m`):**
  - Brier score: mean `(p - y)^2`.
  - Log loss: mean negative log-likelihood, `p` clipped to `[1e-6, 1 - 1e-6]`.
  - Accuracy: share where `(p >= 0.5) == (y == 1)`; and rating accuracy, the share of
    outcomes the outcome job marked `was_correct`.
  - ECE: ten equal-width probability bins, count-weighted mean `|mean p - observed rate|`.
  - 95% percentile bootstrap intervals for Brier, log loss and accuracy: 2000 resamples of
    decisions with replacement, seed `20260101`.
- **Baselines on the same cases:** always-0.5 (Brier 0.25, log loss ln 2, ECE
  `|0.5 - base rate|`); always-HOLD rating accuracy (share with `|alpha| <= 2%`, the outcome
  job's HOLD rule); base rate of outperformance. Also the paired Brier difference against
  always-0.5, with its bootstrap interval.
- **Sample size** and the **data date** (latest `measured_at` used) travel with every
  snapshot. Intervals are not reported below 2 decisions, and no claim is made below the
  sample sizes in the gate.

Access: the latest snapshot is returned by `GET /api/v1/internal/track-record/snapshot`
(header `X-Cron-Secret`). There is no public page.

## Gate (plan 4.6), unchanged

| Result | Publish |
|---|---|
| 3m Brier beats always-0.5 **and** the best simple baseline, interval excludes it | track-record page: Brier, accuracy, reliability diagram, sample size, intervals, the losses, methodology, this pre-registration hash |
| Beats chance, not the baselines | methodology and live record only |
| Worse than chance | nothing; treat as a product bug |

Publishing rules: report forecast accuracy, never portfolio returns; no P&L curves; counsel
reviews the page against the SEC Marketing Rule first; "Not investment advice" footer; data
date shown. No public page is built until this gate is passed. The plan expects roughly 300
matured decisions before intervals mean much, about six months after the first run.

Note that the plan's simple baselines of momentum and sector-relative momentum require price
history inputs that are out of scope for the nightly aggregate; they belong to the post-cutoff
backtest (4.4).
