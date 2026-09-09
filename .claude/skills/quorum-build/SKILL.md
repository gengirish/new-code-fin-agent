---
name: quorum-build
description: Phase-by-phase build workflow for Quorum SaaS from MASTER_PROMPT.md. Use when starting a new phase, scaffolding the repo, or deciding what to build next for the AI financial analyst product.
---

# Quorum Build Workflow

## Source of truth

`MASTER_PROMPT.md` — Part 3 is the paste-ready agent prompt; Part 4 is the phase checklist.

## Phases

| Phase | Deliverable |
|-------|-------------|
| 0 | docker-compose (PG+Redis), app factory, `/health`, CI |
| 1 | Alembic schema, RLS, Clerk/WorkOS auth, RBAC, API keys |
| 2 | Ingestion `Source` interface, evidence rows with spans |
| 3 | LangGraph + Postgres checkpointer, Arq worker, Redis→SSE |
| 4 | decisions/outcomes/lessons flywheel, Decision Journal API |
| 5 | Cited reports (R2), watchlist autopilot, alerts |
| 6 | Next.js War Room, Trust panel, Journal, Stripe billing |
| 7 | Eval harness gates CI, LangSmith, cost metering |
| 8 | Deploy configs, compliance surface, load test |

## Phase exit criteria

1. `pytest` + eval harness green
2. No god-files (>400 lines)
3. Summarize changes + next phase
4. Commit (when user asks)

## Phase 0 first steps

1. Propose file tree to user before bulk code
2. `docker-compose.yml`: postgres:16 + pgvector, redis:7, api, worker
3. `quorum/main.py` factory + `/health`
4. `.github/workflows/ci.yml`: lint, pytest, typecheck
5. `.env.example` with all vars documented

## Metrics to instrument from day one

- Time-to-thesis
- Rolling calibration / hit-rate
- % theses shipped to IC
- Cost per analysis run
