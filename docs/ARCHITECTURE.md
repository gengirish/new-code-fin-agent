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
├── domain/        # enums, models, credibility, contradictions (pure)
├── repositories/  # one aggregate per repo
├── agents/        # LangGraph graph, nodes, prompts, state
├── ingestion/     # Source interface + yahoo, sec, news, social, adapter
├── workers/       # Arq tasks
├── evals/         # CI harness + golden fixtures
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

## Trust layer (Salvage Phase E)

| Stage | Module | Output in state |
|-------|--------|-----------------|
| After analysts | `domain/credibility.py` | `credibility_scores`, `source_credibility`, `aggregate_credibility` |
| Before PM | `domain/contradictions.py` | `contradictions`, `confidence_band` |
| PM node | conviction adjustment | Lower conviction when band is low or high-severity conflicts |

Persisted on run completion: `analysis_runs.config.trust`. Exposed on `GET /analysis/runs/{id}`.

## Core data model (tenant-scoped, RLS on `org_id`)

| Table | Role |
|-------|------|
| `evidence` | Provenance spans + metadata + optional embedding |
| `claims` / `claim_evidence` | Agent outputs cite evidence |
| `analysis_runs` / `agent_steps` | Durable run + per-node output |
| `decisions` / `outcomes` / `lessons` | Flywheel + pgvector retrieval |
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
