# Quorum Technology Stack

Locked choices from `MASTER_PROMPT.md`. Do not swap without explicit user approval.

## Backend

| Concern | Choice |
|---------|--------|
| Runtime | Python 3.12 |
| API | FastAPI (async), Pydantic v2 |
| ORM | SQLAlchemy 2.0 typed |
| Migrations | Alembic only |
| Database | Neon Postgres + pgvector |
| Cache / queue | Upstash Redis |
| Background jobs | Arq (async) |
| Agents | LangGraph + `langgraph-checkpoint-postgres` |
| LLM | Cost-tier gateway with ordered fallback — currently `claude-haiku-4-5` (fast and standard, with `claude-sonnet-5` as fallback) and `claude-sonnet-5` (premium). Verify model ids against each provider's live `/v1/models` before editing `TIER_ROUTES`. |
| Embeddings | Google `gemini-embedding-001` (1536-dim via MRL `output_dimensionality`), deterministic stub fallback. No ANN index on the vector columns yet — retrieval is a sequential scan. |
| Object storage | Cloudflare R2 |
| Observability | Langfuse (LLM traces, self-hostable), OpenTelemetry, Sentry |

## Frontend

| Concern | Choice |
|---------|--------|
| Framework | Next.js 15 App Router |
| Language | TypeScript |
| Styling | Tailwind CSS |
| Components | shadcn/ui |
| Data | TanStack Query + SSE for run streams |
| Auth | Clerk (organizations) |

## Infrastructure

| Service | Provider |
|---------|----------|
| Frontend host | Vercel |
| API + worker | Fly.io or Railway |
| Database | Neon |
| Redis | Upstash |
| Payments | Stripe (seats + usage metering) |
| Analytics | PostHog |

## Dev local

```yaml
# docker-compose services
postgres: pgvector/pgvector:pg16
redis: redis:7-alpine
api: uvicorn quorum.main:app
worker: arq quorum.workers.settings.WorkerSettings
```

## Planned repo layout

```
new-code-fin-agent/
├── quorum/              # Python backend package
├── frontend/            # Next.js app
├── docker-compose.yml
├── .github/workflows/
├── alembic/             # or quorum/alembic/
├── evals/
├── MASTER_PROMPT.md
├── AGENTS.md
└── docs/
```

## Personal Cursor skills to combine

These live in `~/.cursor/skills/` or Vercel plugin — not copied into repo:

- `deploy-vercel` — frontend deployment
- Vercel `nextjs`, `shadcn`, `ai-sdk`, `workflow`
- Vercel `auth` — Clerk integration guidance

## Compliance defaults

- RLS on all tenant data
- Append-only audit log
- "Not investment advice" on all thesis surfaces
- Data export + deletion endpoints (Phase 8)
- No default secrets in code
