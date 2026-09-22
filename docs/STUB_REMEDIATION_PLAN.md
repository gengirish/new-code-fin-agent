# Stub & Mock Remediation Plan

Status: Phase 0 implemented · 2026-09-21

Quorum's promise is "never fake conviction." Today that holds when stub mode is
switched on deliberately. It does **not** hold for the fallbacks that fire on their
own when a provider fails. This plan closes each mocked surface in five phases,
ordered by how much each one can mislead a user.

## Surfaces addressed

| # | Surface | Location | Risk today |
|---|---------|----------|------------|
| S1 | Ingestion falls back to `[STUB]` evidence on network error or empty result | `ingestion/{yahoo,sec,news,social}.py` | **High**: a live run can mix synthetic evidence in, and `run.mode` stays `live` |
| S2 | Run `mode` reflects only the LLM stub flag | `services/analysis_service.py:104,585` | **High**: hides S1 |
| S3 | LLM gateway quietly stubs when a provider package is missing or model build fails | `agents/llm_gateway.py:389-393` | High: production guard only checks keys at boot |
| S4 | Outcome returns come from a hash when no price series exists | `services/memory_service.py:485-511` | **High**: poisons calibration; `outcomes` has no source column |
| S5 | Lesson embeddings fall back to hash vectors | `services/embedding_service.py:78-89` | Medium: retrieval silently becomes non-semantic |
| S6 | Headline sentiment is a placeholder (`neutral`, score `None`) | `ingestion/payloads.py:68`, `adapter.py:200` | Medium: sentiment analyst has no real signal |
| S7 | Data deletion only logs a request | `services/compliance_service.py:91-116` | **High (compliance)**: user is told data will be deleted within 30 days |
| S8 | Worker health task returns `ok` without checking anything | `workers/tasks.py:46` | Low |
| S9 | Stripe, R2 and email are optional in production (warn only) | `infra/production.py:49-58`, `billing_service.py`, `storage.py`, `email_client.py` | Medium |
| S10 | Dev auth bypass and `@users.clerk` placeholder emails | `config.py:135`, `services/auth_service.py:31-50` | Medium |
| S11 | Stub-mode HITL auto-approve; demo journal seed | `workers/tasks.py:181`, `scripts/seed_demo_journal.py` | Low (dev only), but must stay contained |

---

## Phase 0: Make stubs visible and queryable (done, branch `phase0-stub-visibility`)

**Goal:** the system knows, and records, every place where synthetic data entered
a run, outcome or lesson. Every later phase relies on this.

As built:

1. **Run data-quality summary (S1, S2)**
   - Migration `010_data_quality_sources` adds `analysis_runs.data_quality JSONB NOT NULL DEFAULT '{}'`.
     Shape: `{"llm": "live|stub", "evidence_count": n, "stub_evidence_count": n,
     "sources": {"<source_type>": {"items", "stub_items", "stub", "reasons": [...]}}}`.
   - Computed in `AnalysisService._record_data_quality` from the evidence rows the run
     actually loads (`metadata.stub` / `stub_reason`), before the graph starts. The pure
     logic lives in `quorum/domain/data_quality.py`.
   - `run.mode` is now `live` | `degraded` | `stub` (`derive_run_mode`). `stub` also covers
     `QUORUM_INGESTION_STUB`, matching `/health`. A gateway that falls back to stub mid-run
     still ends the run as `stub`.
2. **Outcome/lesson provenance (S4, S5)**
   - Same migration: `outcomes.returns_source` and `lessons.embedding_source`, both
     **nullable**. New rows always get a value; NULL means "written before 010, unlabeled".
     (A `DEFAULT 'price_series'` would have labeled legacy stub rows as real.)
   - No backfill in the migration: these tables use `FORCE ROW LEVEL SECURITY`, so a
     cross-org UPDATE could see no rows. Instead, `scripts/backfill_data_sources.py`
     (dry run by default, `--apply` to write) runs per org. It classifies rows exactly by
     recomputing the deterministic stub return / stub embedding and comparing.
   - The demo journal seed now writes `returns_source='stub'`. Demo outcomes seeded
     before this change can't be detected by the backfill (their returns are
     hand-written); the Phase 1 purge removes them by their fixed decision ids.
3. **Observability**
   - `run_degraded` warning log with the stubbed sources and reasons; the Langfuse trace
     carries the run's mode and the trace output includes it.
   - `/health` gains `fallbacks_24h` (degraded runs in the last 24h, from Redis hourly
     buckets in `infra/fallback_metrics.py`; null when Redis is down).
4. **Surfaces**
   - `GET /runs/{id}` returns `data_quality`; journal outcomes/lessons return their source.
   - War room: `StubModeBanner` has a `degraded` variant listing stubbed sources and reasons.
   - Journal detail: "Stub returns" badge on stub outcomes.
   - Report HTML/PDF: a STUB RUN / DEGRADED DATA banner, and "Data mode" under
     Methodology. (Reports previously carried no stub label at all.)

**Tests:** `tests/test_data_quality.py` (21 tests, including an RLS-scoped persistence test),
plus source-label assertions in `test_memory_service.py` and `test_health.py`.

**Found along the way:** `_stub_return` is degenerate. It unpacks random bytes as a
float and takes `% 1000`, so about half of all values are exactly ±0.1 or ±0.06. This
matters little once Phase 1 stops writing stub returns in production, but stub-mode
calibration demos show clustered, unrealistic returns.

---

## Phase 1: Stop silent fallbacks in production (≈4 days)

**Goal:** in production, a missing provider leads to a clear failure or a clearly
degraded result. It never leads to fabricated data.

1. **Ingestion fallback policy (S1)**
   - New setting `INGESTION_FALLBACK = stub | omit | fail` (default `stub` in dev and
     `omit` in production). With `omit`, the source returns an empty `SourceResult` with
     `unavailable=True, reason=...` and no synthetic items. Analysts are told
     "source unavailable" and must not make claims from it.
   - Mark core sources (Yahoo prices, SEC). If a core source is unavailable, the run fails
     with a user-facing `DataUnavailableError` (domain error → 503) instead of
     producing a thesis.
2. **LLM gateway (S3)**
   - In production, a missing provider package or model-build error raises instead of
     returning `DeterministicStubChatModel`. The route fallback (`_invoke_on_next_route`)
     still applies. Only the stub fallback at the end of the chain goes away.
   - The worker runs `validate_production_settings(role="worker")` at startup (verify it's wired).
3. **Outcomes (S4)**
   - When no price series exists: in production, **defer** measurement (record nothing and
     retry on the next outcomes job) instead of writing `_stub_return`. Keep `_stub_return` for
     `QUORUM_INGESTION_STUB` runs only.
   - Calibration queries in `repositories/outcome.py` / `api/v1/journal.py` filter
     `returns_source != 'stub'` by default, with a `include_stub` flag for dev.
4. **Embeddings (S5)**
   - In production, if Gemini fails: store the lesson with `embedding = NULL` and queue a
     re-embed job. Never store a hash vector.
   - PM lesson retrieval excludes `embedding_source = 'stub'` rows in live runs.
5. **Purge existing contamination** (decided: delete)
   - One-off script `scripts/purge_stub_rows.py`, dry-run by default, `--apply` to delete.
     It deletes, per org and through repositories: `[STUB`-prefixed evidence (and its
     `claim_evidence` links), stub outcomes, stub-embedded lessons, and demo-seeded rows.
     Decisions and runs stay. Degraded/stub runs are relabeled, not deleted, so the
     journal history remains complete.
   - Before `--apply`: take a Neon branch snapshot. Write one `audit_logs` entry per org
     with the counts deleted (the append-only log records the purge; it isn't edited).
   - Run after Phase 1 deploys, so no new stub rows arrive during the purge.

**Tests:** live-mode test with a network-failing Yahoo → run fails with `DataUnavailableError`;
news failing → run completes, `degraded`, zero `[STUB]` evidence rows; outcome job with
no prices writes no row; calibration ignores stub outcomes.
**Exit:** `grep "[STUB"` over production evidence/lessons created after deploy returns nothing.

---

## Phase 2: Replace the placeholder features (≈1–1.5 weeks)

1. **Headline sentiment (S6)** (decided: LLM classification on the `fast` tier, not FinBERT.
   It keeps per-headline evidence ids in one structured call and adds no `torch` dependency
   or extra memory to the Fly worker. Drift is covered by the eval gate below.)
   - Add `domain/sentiment.py` (pure: aggregation, label thresholds) and a batched
     classification call on the `fast` tier.
   - If the fast-tier route is unavailable, sentiment is marked unavailable and the run
     finishes `degraded`. No neutral placeholder. It returns a label + score **and the evidence
     id** for each headline, so sentiment claims keep provenance.
   - Cache per (ticker, headline hash) in Redis. Cap at 20 headlines per run to bound cost.
   - Stub mode: deterministic, `[STUB]`-labeled scores. Remove `"placeholder": True`.
   - Eval: add a small labeled headline set to `quorum/evals/` and gate CI on accuracy
     not regressing.
2. **Data deletion (S7)**
   - `request_data_deletion` schedules `delete_org_data_task` (Arq, deferred job) after a
     **30-day** grace period (decided), cancellable by an org admin. Email the org
     owner when the request is made and 7 days before execution.
   - The task deletes in FK order through repositories (one per aggregate): claims/claim_evidence →
     evidence → agent_steps → reports (and R2 objects) → outcomes/lessons → decisions →
     runs → watchlists → memberships; LangGraph checkpoints for the org's thread ids;
     Stripe customer cancel; Clerk org deletion.
   - **`audit_logs` is append-only and stays.** Until legal review decides otherwise,
     entries are kept in full. Build the scrub step (PII in `metadata` only) behind a
     setting that is off by default, so enabling it later needs no code change.
     Record `DATA_DELETION_COMPLETED`.
   - Status endpoint `GET /compliance/deletion/{request_id}`; update
     `docs/COMPLIANCE.md` and change the user-facing message so it describes what really happens.
   - Test: seed org A + B, delete A → A has zero tenant rows, B untouched, audit entry present.
3. **Worker health (S8)**
   - `health_check_task` runs `SELECT 1` on the worker's DB session and pings Redis. It
     reports the LLM/ingestion mode so `/health` can show worker status as well as API status.

**Exit:** no `placeholder`/`stub — manual review` strings remain on production paths.

---

## Phase 3: Harden external integrations (≈3 days)

1. **Production guard (S9)**: `validate_production_settings` fails at boot if Stripe
   (when `BILLING_ENABLED=1`), R2, or AgentMail are missing. The feature-flag escape hatch
   is explicit, not implied by a missing key. The billing stub URL cannot be returned when
   `APP_ENV=production`.
2. **Email (S9)**: when the email provider is `stub`, `share-report-by-email` returns an error
   in production instead of a fake `message_id`.
3. **Auth (S10)**
   - Dev bypass only when `APP_ENV=development` **and** `DEV_AUTH_BYPASS=1` is set explicitly.
     A staging deploy with no Clerk keys should fail to start, not fall open.
   - Placeholder emails: after sign-in, prompt the user to confirm an email when theirs is
     `@users.clerk`, and show it in settings. Report emails are already skipped for these addresses.
4. **Preflight**: `scripts/preflight_production.py` checks all of the above, plus that
   no degraded runs occurred in the last 24h (`/health.fallbacks_24h`).

---

## Phase 4: Contain dev and demo fixtures (≈1 day)

1. **HITL auto-approve (S11)**: gate `_maybe_auto_resume_stub` on
   `APP_ENV != production` in addition to stub mode, and record the auto-approval as
   `actor = system:auto_resume_stub` in the audit log so it's never mistaken for a
   human sign-off.
2. **Demo journal seed (S11)**: refuse to run when `APP_ENV=production`. Seeded outcomes
   get `returns_source='stub'` (from Phase 0), so calibration excludes them.
3. **CI guard**: add a test that imports production code paths with `APP_ENV=production`
   and asserts that no module-level stub is reachable without the explicit flags.

---

## Sequencing & decisions needed

```
Phase 0 ──► Phase 1 ──► Phase 3
   └──────► Phase 2 (sentiment, deletion, worker health — parallel with 1)
Phase 4 anytime
```

Decisions (2026-09-21):

1. **Degraded runs:** when news or social fails in production, the run completes and is
   labeled `degraded`. Yahoo prices and SEC remain core sources; if either fails, the run fails.
2. **Deletion:** 30-day grace period. **Audit-log scrubbing is open: needs legal input.**
   Until then, entries are kept in full and the scrub step ships disabled.
3. **Sentiment:** LLM classification on the fast tier.
4. **Existing stub rows in production:** delete, using the Phase 1 purge script after
   a snapshot. Runs and decisions are relabeled, not deleted.
