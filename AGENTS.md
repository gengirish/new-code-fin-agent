# AGENTS.md — Quorum

> AI research team for boutique investment firms. Produces defensible, auditable investment theses.

## Start here

1. Read **`MASTER_PROMPT.md`** (Part 3 = build prompt, Part 4 = phases)
2. Read **`docs/README.md`** — documentation index and current status
3. Follow **`.cursor/rules/quorum-core.mdc`** (always on)
4. Use **`.cursor/skills/`** for domain workflows
5. Port logic via **`quorum-salvage`** — do not copy old project structure
6. Update docs via **`quorum-docs`** after phases or deploy changes ship

## Product one-liner

Quorum is an AI research team that produces defensible, auditable investment theses — it shows its evidence, debates itself, remembers every call, and proves whether it was right.

## Architecture (strict)

```
api (thin routers) → services → domain → repositories → infra
agents/ + workers/ (LangGraph + Arq) — never in request path for long runs
```

| Layer | Tech |
|-------|------|
| API | FastAPI, Pydantic v2, SQLAlchemy 2 async |
| DB | Neon Postgres + pgvector + RLS |
| Queue/cache | Upstash Redis, Arq worker |
| Agents | LangGraph + Postgres checkpointer |
| Frontend | Next.js 15, shadcn/ui, TanStack Query |
| Auth | Clerk orgs + scoped API keys |
| Storage | Cloudflare R2 |
| Billing | Stripe seats + usage |

## Build phases

| # | Goal |
|---|------|
| 0 | Skeleton, docker-compose, health, CI |
| 1 | Schema, RLS, auth, RBAC |
| 2 | Ingestion + evidence provenance |
| 3 | Durable agents + SSE streaming |
| 4 | Flywheel + Decision Journal |
| 5 | Reports + watchlist autopilot |
| 6 | Product UI + billing |
| 7 | Evals + observability |
| 8 | Deploy + compliance |

**Current status:** Phases 0–6 shipped; Salvage A–H complete (ingestion depth, trust layer, flywheel math). Live in production. See `docs/README.md`.

## Key differentiators (must be first-class)

1. **Provenance** — every claim → evidence span
2. **Adversarial debate** — bull/bear/risk → calibrated conviction
3. **Flywheel** — decision → outcome → lesson → better future runs
4. **Auditability** — immutable logs, exportable evidence graph

## Reference projects (local)

| Path | Purpose |
|------|---------|
| `../financial-data-ingestion` | Primary domain logic to salvage |
| `../TradingAgents` | Upstream graph + LLM clients |
| `../social-media-agency` | FastAPI SaaS patterns (RLS, SSE, Stripe) |
| `../multi-agent-deep-research` | Citation/credibility UX patterns |

Details: `docs/REFERENCE_PROJECTS.md`

## Non-goals

- Robo-advisor / trade execution for retail
- Generic "chat with portfolio"
- Unauthenticated admin/setup endpoints
- SQLite or local filesystem artifacts in production

## Quality bar

- Alembic-only schema
- pytest + eval harness green in CI
- No files > ~400 lines
- Stub mode labeled when no LLM keys
