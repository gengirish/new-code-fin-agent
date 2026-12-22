# Quorum Architecture

Concise system map. Full spec: [`MASTER_PROMPT.md`](../MASTER_PROMPT.md) Part 2.

## Request path vs agent path

```
Browser (Next.js) ──HTTP/SSE──► FastAPI (thin routers)
                                    │
                                    ▼
                              services (use-cases)
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
                 domain         repositories      infra
                 (pure)         (SQLAlchemy)    db, redis, R2, LLM

Long runs: API enqueues Arq job ──► worker ──► LangGraph (Postgres checkpointer)
                                      │
                                      └── Redis pub/sub ──► SSE ──► War Room UI
```

**Rule:** No business logic in routers. No SQL in services. No HTTP in workers except health.
Routers and workers call services only — never repositories. Services raise
`domain/errors.py`, never `HTTPException`. Conventions: [`.cursor/rules/fastapi-backend.mdc`](../.cursor/rules/fastapi-backend.mdc).

## Backend modules

```
quorum/
├── api/           # FastAPI routers + deps (auth, RLS context)
├── services/      # analysis, ingestion, evidence, memory, report, billing, api_key, compliance
├── domain/        # enums, models, errors, credibility, contradictions, rating, benchmarks, risk
├── repositories/  # one aggregate per repo
├── agents/        # LangGraph graph, nodes, prompts, state
├── ingestion/     # Source interface + yahoo, sec, news, social, adapter
├── workers/       # Arq tasks
├── evals/         # CI gate: runs the stub graph over a golden panel, scores output + backtest
└── alembic/       # schema authority
```

- **Errors:** `domain/errors.py` defines `QuorumError` and subclasses; the handler in `main.py`
  maps them to 401/403/404/500/503 with the same `{"detail": ...}` body as `HTTPException`.
- **API keys:** `services/api_key_service.py` owns issuance (raw key shown once), SHA-256
  hashing, revocation, audit entries, and `verify(raw_key)`. `ApiKeyRepository` is storage only.

### Layering status (2026-09-11)

The `api → services → repositories` boundary is now enforced in the code: no raw SQLAlchemy
in services, routers, or workers (except `/health`). Known remaining debt:

- `domain/models.py` is the SQLAlchemy ORM, so "domain" is not persistence-free. Only the
  credibility, contradictions, rating, benchmarks, and risk modules are pure.
- Services still call `set_org_context` even though `get_current_org` / worker tasks already
  set it. Some calls are load-bearing (billing webhooks and auth resolve the org mid-call),
  and `tests/test_rls.py` can't catch regressions under a superuser DB role, so none were removed.
- Services import concrete infra (storage, Clerk, Redis, Stripe, httpx) and
  `agents/state.py` types directly. There are no ports except the ingestion `Source` ABC.
- `analysis_service.py`, `ingestion_service.py`, `memory_service.py`, and `workers/tasks.py`
  are over the ~400-line guideline.
- The worker path for API-created ingestion runs (`IngestionService.run_queued_ingestion`)
  skips the price-history step that `ingest_ticker` runs. This predates the refactor and is unconfirmed as intended.

## Agent graph (fixed topology)

```
fundamentals → sentiment → news → technical
    → credibility_scorer
    → bull ⇄ bear (bounded rounds)
    → trader
    → risk (aggressive → conservative → neutral, bounded rounds)
    → contradiction_detector
    → portfolio_manager → END
```

Every node emits **typed claims** with `evidence_ids` (min 1). Stub mode when no LLM keys — always labeled.

## LLM cost-tier routing (`agents/llm_tiers.py`)

| Tier | Nodes | Route as of 2026-12-10 |
|------|-------|------------------------|
| `fast` | 4 analysts | `claude-haiku-4-5` → `claude-sonnet-5` |
| `standard` | debate, trader, risk | `claude-haiku-4-5` → `claude-sonnet-5` |

NIM `openai/gpt-oss-20b` was the fast tier's first route until it reached end of life on
2026-11-18 (410 Gone). It was removed on 2026-12-10 rather than replaced: the NIM key lists
models but every chat request returns 403, so no replacement id could be verified. Re-add a
NIM route only with a model id that passes a real chat request.
| `premium` | portfolio manager | `claude-sonnet-5` → `claude-haiku-4-5` |

A 404/410 mid-run walks to the next route in the tier (`_invoke_on_next_route`) rather
than failing the run. **Confirm any new model id against the provider's live
`GET /v1/models`** — on 2026-09-08 every id in this table had been retired and production
analysis fell through every tier. Claude 4.6+ rejects `temperature`, so the gateway omits
it for those models. NIM is credit-metered, so its `MODEL_COSTS` entry is `0.0` and
NIM-served runs are *cost not metered*, not free.

## Trust layer (Salvage Phase E)

| Stage | Module | Output in state |
|-------|--------|-----------------|
| After analysts | `domain/credibility.py` | `credibility_scores`, `source_credibility`, `aggregate_credibility` |
| Before PM | `domain/contradictions.py` | `contradictions`, `confidence_band` |
| PM node | conviction adjustment | Lower conviction when band is low or high-severity conflicts |

Persisted on run completion: `analysis_runs.config.trust`. Exposed on `GET /analysis/runs/{id}`.

## Flywheel math (Salvage Phases F–H)

| Concern | Module | Behavior |
|---------|--------|----------|
| Rating parse | `domain/rating.py` | `parse_rating` + `rating_to_action` — PM node recovers a valid 5-tier rating when structured output is off-scale, so `memory_service` never gets an unparseable action |
| Benchmark routing | `domain/benchmarks.py` | `benchmark_for(ticker)` — `.T→^N225`, `.L→^FTSE`, `.HK→^HSI`, `.DE→^GDAXI`, else `DEFAULT_BENCHMARK` (SPY). Outcome alpha = realized − per-ticker benchmark; the resolved symbol persists on `outcomes.benchmark_symbol` |
| Risk metrics | `domain/risk.py` | Pure VaR / Sharpe / Sortino / beta / max-drawdown (numpy only, no plotting) for optional technical enrichment |
| Eval gate | `evals/stub_graph.py`, `evals/harness.py` | Runs the production graph in forced stub mode over `evals/golden/stub_graph_panel.json` (20 tickers) and fails CI on dangling citations, a changed node path, or missing stub labels. Catches pipeline breaks, not prompt quality: the stub never reads prompt text |
| Backtest eval | `evals/backtest.py` | `decision_accuracy_5d` — action vs forward return on fixed real closes, with a floor in the panel fixture. Stub ratings are a hash of the ticker, so the floor is a pipeline regression pin, not a measure of skill; live skill is measured only by `scripts/phase3_experiments.py --live` |

## Core data model (tenant-scoped, RLS on `org_id`)

| Table | Role |
|-------|------|
| `evidence` | Provenance spans + metadata + optional `vector(1536)` embedding (`gemini-embedding-001`, MRL-truncated). **No ANN index exists** on this or `lessons.embedding` — similarity search is a sequential scan. Fine at current corpus sizes, not as the flywheel accumulates. |
| `claims` / `claim_evidence` | Agent outputs cite evidence |
| `analysis_runs` / `agent_steps` | Durable run + per-node output |
| `decisions` / `outcomes` / `lessons` | Flywheel + pgvector retrieval; `outcomes.benchmark_symbol` records the per-ticker benchmark used for alpha |
| `audit_logs` | Append-only compliance trail |
| `org_data_connections` | Per-org, envelope-encrypted vendor credentials for bring-your-own-data sources. Licensed data is per-org: cache keys and rate limits include `org_id` for credentialed sources. See [DATA_CONNECTIONS.md](DATA_CONNECTIONS.md) |

## Frontend surfaces

| Route | Purpose |
|-------|---------|
| `/war-room` | Live agent stream, conviction, trust panel |
| `/journal` | Decision history + outcomes |
| `/watchlists` / `/alerts` | Autopilot re-runs |
| `/settings` | Org, billing, compliance export |

## External services

See [`STACK.md`](STACK.md). Production topology: [`DEPLOY.md`](DEPLOY.md).
