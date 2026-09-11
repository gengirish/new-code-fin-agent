---
name: quorum-deploy
description: Docker, CI/CD, and cloud deployment for Quorum — Vercel frontend, Fly/Railway API+worker, Neon Postgres, Upstash Redis, R2 storage. Use when configuring docker-compose, Dockerfiles, GitHub Actions, or production env vars.
---

# Quorum Deployment

## Target topology

```
Vercel (Next.js) → Fly.io/Railway (FastAPI + Arq worker)
                        ↓
              Neon Postgres + Upstash Redis + Cloudflare R2
```

## Local docker-compose (Phase 0)

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
    ports: ["5432:5432"]
  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
  api:
    build: .
    command: uvicorn quorum.main:app --host 0.0.0.0 --port 8000
    depends_on: [postgres, redis]
  worker:
    build: .
    command: arq quorum.workers.settings.WorkerSettings
    depends_on: [postgres, redis]
```

## Env vars (`.env.example`)

```
DATABASE_URL=postgresql+asyncpg://...
REDIS_URL=redis://...
CLERK_SECRET_KEY=
LLM_GATEWAY_URL=
LLM_GATEWAY_KEY=
R2_BUCKET=
R2_ACCESS_KEY=
R2_SECRET_KEY=
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
SENTRY_DSN=
STRIPE_SECRET_KEY=
```

## CI (GitHub Actions)

1. lint (ruff, mypy)
2. pytest unit + integration
3. eval harness — **regression fails CI**
4. frontend: lint + build

## Health checks

- API: `GET /health` → DB + Redis ping
- Worker: heartbeat key in Redis

## References

- `financial-data-ingestion/.cursor/skills/system-deployment/SKILL.md`
- `social-media-agency/.cursor/skills/agency-deploy/SKILL.md`
- Personal skill: `deploy-vercel` for frontend

## Rules

- No secrets in repo
- Migrations run in deploy pipeline before traffic
- Separate worker process — never run Arq in API container in prod
