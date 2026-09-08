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

## Backend modules

```
quorum/
├── api/           # FastAPI routers + deps (auth, RLS context)
├── services/      # analysis, ingestion, evidence, memory, report, billing
├── domain/        # enums, models, credibility, contradictions, rating, benchmarks, risk (pure)
├── repositories/  # one aggregate per repo
├── agents/        # LangGraph graph, nodes, prompts, state
├── ingestion/     # Source interface + yahoo, sec, news, social, adapter
├── workers/       # Arq tasks
├── evals/         # CI harness + golden fixtures + backtest (decision_accuracy_5d)
└── alembic/       # schema authority
```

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

| Tier | Nodes | Route as of 2026-09-08 |
|------|-------|------------------------|
| `fast` | 4 analysts | NIM `openai/gpt-oss-20b` → `claude-haiku-4-5` |
| `standard` | debate, trader, risk | `claude-haiku-4-5` → NIM `openai/gpt-oss-20b` |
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
| Backtest eval | `evals/backtest.py` | `decision_accuracy_5d` — action vs forward return on a fixed series; stub-graph only, no live LLM/network in CI |

## Core data model (tenant-scoped, RLS on `org_id`)

| Table | Role |
|-------|------|
| `evidence` | Provenance spans + metadata + optional `vector(1536)` embedding (`gemini-embedding-001`, MRL-truncated). **No ANN index exists** on this or `lessons.embedding` — similarity search is a sequential scan. Fine at current corpus sizes, not as the flywheel accumulates. |
| `claims` / `claim_evidence` | Agent outputs cite evidence |
| `analysis_runs` / `agent_steps` | Durable run + per-node output |
| `decisions` / `outcomes` / `lessons` | Flywheel + pgvector retrieval; `outcomes.benchmark_symbol` records the per-ticker benchmark used for alpha |
| `audit_logs` | Append-only compliance trail |

## Frontend surfaces

| Route | Purpose |
|-------|---------|
| `/war-room` | Live agent stream, conviction, trust panel |
| `/journal` | Decision history + outcomes |
| `/watchlists` / `/alerts` | Autopilot re-runs |
| `/settings` | Org, billing, compliance export |

## External services

See [`STACK.md`](STACK.md). Production topology: [`DEPLOY.md`](DEPLOY.md).
