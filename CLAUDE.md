# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Quorum** — an AI research team for boutique investment firms (2–50 people) that produces defensible, auditable investment theses. The four differentiators that must stay first-class: **provenance** (every claim links to an evidence span), **adversarial debate** (bull/bear/risk agents → calibrated conviction), **flywheel** (decision → outcome → lesson feeds future runs), and **auditability** (append-only logs, exportable evidence graph).

Non-goals: robo-advisor, trade execution, generic "chat with portfolio". Never fake conviction — stub-mode runs must be labeled.

Read `MASTER_PROMPT.md` (product spec + build phases) before major changes. `AGENTS.md`, `docs/ARCHITECTURE.md`, and `docs/DEPLOY.md` give onboarding, architecture, and deploy detail. The `.cursor/rules/*.mdc` files are authoritative per-layer conventions (backend, DB/RLS, agents, frontend, compliance) — consult the one matching the code you touch.

## Commands

### Backend (Python 3.12, package `quorum/`)

```bash
docker compose up -d postgres redis          # local Postgres (pgvector) + Redis
pip install -e ".[dev]"                       # install with dev extras (pytest, ruff)

# Tests require a running Postgres reachable via DATABASE_URL (else DB tests skip).
export DATABASE_URL="postgresql+asyncpg://quorum:quorum@localhost:5432/quorum"
alembic upgrade head                          # apply migrations (conftest also does this)
pytest tests/ -v                              # full suite
pytest tests/test_analysis.py -v              # single file
pytest tests/test_analysis.py::test_name -v   # single test
pytest -k "rls or auth"                       # by keyword

ruff check quorum tests                        # lint
ruff format quorum tests                       # format (line-length 100)

uvicorn quorum.main:app --reload               # run API (also `quorum-api` script)
arq quorum.workers.settings.WorkerSettings     # run the Arq worker
python scripts/seed_dev.py                      # seed local dev data
```

Tests run offline via stub fixtures — `analysis_stub_env` sets `QUORUM_LLM_STUB=1`, `ingestion_stub_env` sets `QUORUM_INGESTION_STUB=1`. Dev auth is auto-enabled in `conftest.py`. Never set these stub flags in production.

### Frontend (`frontend/`, Next.js 15 + React 19)

```bash
cd frontend
npm run dev                                     # dev server
npm run build                                   # icons + next build
npm run lint
npm run test:e2e                                # Playwright, all specs
npm run test:e2e:smoke                          # marketing/settings smoke specs
npm run test:e2e:journey                        # war-room / journal journeys
```

## Architecture

### Strict backend layering (do not violate)

```
api/ (thin routers) → services/ (use-cases) → domain/ (pure models) → repositories/ (SQLAlchemy) → infra/
agents/ + workers/  run the LangGraph analysis — never in the HTTP request path for long runs
```

- **No business logic in routers**; **no raw SQLAlchemy in services** (go through a repository — one per aggregate). Routers get `db`, `get_current_org`, and RBAC guards from `api/deps.py`.
- **Routers and workers call services only** — never repositories or a service's private `_repo` attributes. **Services never import `fastapi`**: they raise `quorum/domain/errors.py` exceptions, mapped to HTTP status in `main.py`. Remaining layering debt is listed in `docs/ARCHITECTURE.md` → "Layering status".
- Long work is dispatched to Arq (`workers/tasks.py`); the router returns a run id immediately.

### The analysis graph (`quorum/agents/graph.py`)

Fixed LangGraph topology, one node per stage, each emitting **typed claims with ≥1 evidence ref**:

```
fundamentals → sentiment → news → technical (analysts)
  → credibility_scorer → bull ⇄ bear (bounded debate rounds)
  → trader → risk_aggressive → conservative → neutral (bounded risk rounds)
  → contradiction_detector → portfolio_manager (END)
```

- Compiled with a **Postgres checkpointer** (never SQLite) and `interrupt_before=["portfolio_manager"]` for human-in-the-loop via LangGraph `interrupt()`.
- Executed by the worker, which streams events to Redis; the API exposes them as SSE at `/api/v1/runs/{id}/stream`. Frontend consumes via `useRunStream`.
- The PM node writes a `decisions` row (conviction + dissent), retrieves top-k `lessons` via pgvector before its final prompt, and logs token cost to the run.

### LLM cost-tier routing (`quorum/agents/llm_tiers.py`)

Nodes map to tiers — `fast` (analysts), `standard` (debate/trader), `premium` (PM). Each tier has an ordered provider list that falls back to the next when an API key is missing **or when a model has been retired by its provider** (`_invoke_on_next_route`). As of 2026-12-10 the routes are `fast` and `standard` → `claude-haiku-4-5` (falling back to `claude-sonnet-5`), `premium` → `claude-sonnet-5`; the Groq/Google/OpenAI routes were removed on 2026-09-08 because every model in them had been decommissioned and returned 404/410, and the NIM `openai/gpt-oss-20b` route on 2026-12-10 after its end of life (the NIM key returns 403 on every chat request, so no replacement could be verified). **Re-add a route only with a model id confirmed against that provider's live `GET /v1/models`, never from memory** — stale ids in this table took the whole system down. Note Claude 4.6+ models reject `temperature`, so the gateway omits it for them. `MODEL_COSTS` meters USD per run. When no LLM keys are present, `QUORUM_LLM_STUB` forces deterministic labeled output (`run.mode = "stub"`).

### Data model & multi-tenancy

- **Schema is Alembic-only** (`alembic/versions/`) — never `create_all()` at runtime, no unauthenticated setup/seed endpoints. RLS policies ship in the same migration as their table.
- **Every tenant table has `org_id UUID NOT NULL` with Postgres RLS.** Session context (`SET app.current_org_id`) is set once in `get_db` / worker middleware — repositories never set it themselves. Cross-org isolation is covered by `tests/test_rls.py`. The API and worker connect as `quorum_app` (migration 020), which has no `BYPASSRLS`; Alembic connects as the owner via `MIGRATION_DATABASE_URL`. CI runs the suite as `quorum_app`, so a query without org context returns nothing and fails there. Repositories also filter by `org_id` themselves: any lookup or update by id takes a required keyword-only `org_id` (see `.cursor/rules/database-rls.mdc`).
- First-class domain tables (not log lines): `evidence`, `claims`, `claim_evidence`, `decisions`, `outcomes`, `lessons`. `evidence.embedding` and `lessons.embedding` are pgvector `vector(1536)` columns, written by `gemini-embedding-001` at `output_dimensionality=1536`. **No ANN index exists on either** — similarity search is a sequential scan. (An earlier version of this file claimed an ivfflat cosine index; no migration creates one.) Adding an IVFFlat/HNSW index under `vector_cosine_ops` is outstanding.
- **`audit_logs` is append-only** — never UPDATE/DELETE. Log: decision finalized, report shared, member invited, API key created, data export.

### Ingestion (`quorum/ingestion/`)

Source adapters (Yahoo, SEC filings, news providers, social) behind a common `base` interface, coordinated by `orchestrator.py`, with `cache` + `rate_limit`. Everything produces provenance-bearing evidence.

### Infra & external services

`infra/` wraps db, Redis, R2/S3 storage (`storage.py` — artifacts never on local filesystem in prod), the email client (AgentMail, domain `intelliforge.tech`), telemetry, and run streaming. Auth is Clerk orgs + scoped/hashed API keys; billing is Stripe (seats + usage); PDFs via `xhtml2pdf` in `services/report_pdf.py`.

## Deployment

Production: Vercel frontend (`https://quorum.intelliforge.tech`) → Fly API (`new-code-fin-api`) → Neon Postgres, with a separate Fly worker (`quorum-worker`) and Upstash Redis. Redis must use the **write** token for Arq enqueue/consume. Run `alembic upgrade head` before serving traffic on a release. Full runbook: `docs/DEPLOY.md`.

## Conventions

- Keep files under ~400 lines.
- The "Not investment advice" disclaimer appears on every thesis view, shared report, and PDF footer.
- One auth provider (Clerk) — no JWT + Clerk + API-key sprawl. Secrets come from env/secret manager only; `.env.example` documents all vars with placeholders.
