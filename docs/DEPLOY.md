# Quorum — Production Deploy Runbook

One-page checklist for Fly.io API + worker, Neon Postgres, Upstash Redis, Vercel frontend.

## Topology

```
Vercel (Next.js)  →  Fly API (new-code-fin-api)  →  Neon Postgres
                              ↓ enqueue
                     Fly Worker (quorum-worker)  →  Upstash Redis (Arq)
```

## 1. Secrets (Fly + Vercel)

Set on **both** `new-code-fin-api` and `quorum-worker` unless noted.

| Variable | API | Worker | Notes |
|----------|-----|--------|-------|
| `DATABASE_URL` | yes | yes | `postgresql+asyncpg://quorum_app:…@…neon.tech/…?sslmode=require` — the app role, never the owner (see "Database roles") |
| `MIGRATION_DATABASE_URL` | yes | no | Owner-role URL (`neondb_owner`), read only by Alembic |
| `REDIS_URL` | yes | yes | **Write token** — see format below |
| `NIM_API_KEY` | yes | yes | **Required** — the `fast` tier (4 analyst nodes) routes here |
| `ANTHROPIC_API_KEY` | yes | yes | **Required** — `standard` and `premium` tiers route here |
| `ANTHROPIC_API_KEY_BACKUP` | yes | yes | Second Claude key, used on 429 failover |
| `CLERK_SECRET_KEY` | yes | no | API auth only — worker has no HTTP surface |
| `CLERK_JWKS_URL` | yes | no | JWT verification (API) |
| `CORS_ORIGINS` | yes | no | e.g. `https://app.example.com` |
| `CRON_SECRET` | API only | Protects `/api/v1/internal/cron/*` |
| `ALERT_WEBHOOK_URL` | optional | Slack/Discord webhook for thesis_changed alerts |
| `R2_*` | optional | Report artifact storage |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | optional | LLM tracing. Set on **both** apps — runs execute in the worker. `LANGFUSE_BASE_URL` for a self-hosted instance |
| `SENTRY_DSN` | optional | Error tracking |
| `GROQ_API_KEY` / `GOOGLE_API_KEY` / `OPENAI_API_KEY` | optional | No tier routes to these by default — their previous models were retired. Harmless to leave set. |
| `QUORUM_LLM_STUB` | never in prod | Forces labeled stub output **even when keys exist** |
| `QUORUM_LLM_STUB` | dev/CI only | Unset in production — forces labeled stub output even when keys exist |
| `QUORUM_INGESTION_STUB` | dev/CI only | Do not set in `fly.toml` — forces synthetic Yahoo/SEC/news data |

### Upstash Redis URL (write token)

Arq enqueue (API) and job consume (worker) need **read/write** access:

```
rediss://default:YOUR_WRITE_TOKEN@YOUR_HOST.upstash.io:6379
```

Do not use the read-only token — job enqueue will fail silently or error.

```bash
fly secrets set REDIS_URL='rediss://default:TOKEN@host.upstash.io:6379' -a new-code-fin-api
fly secrets set REDIS_URL='rediss://default:TOKEN@host.upstash.io:6379' -a quorum-worker
```

## 2. Database migrations (Alembic)

Run once per release **before** traffic, or via SSH after deploy:

```bash
fly ssh console -a new-code-fin-api -C "alembic upgrade head"
```

Alembic connects as `MIGRATION_DATABASE_URL` when it is set, else `DATABASE_URL`. The app
role (`quorum_app`) cannot run DDL, so wherever the app connects as `quorum_app` the
owner URL must be in `MIGRATION_DATABASE_URL`.

Local against Neon:

```bash
MIGRATION_DATABASE_URL='postgresql+asyncpg://neondb_owner:…' alembic upgrade head
```

New tables pick up `quorum_app`'s SELECT/INSERT/UPDATE/DELETE grants from the default
privileges migration 020 sets, as long as the migration runs as the same owner role. A
table that must be append-only revokes UPDATE and DELETE in its own migration, as 020
does for `audit_logs`.

## 3. Deploy API and worker

```bash
fly deploy -c fly.toml          # API — min_machines_running=1 (no cold start)
fly deploy -c fly.worker.toml   # Arq worker — no public HTTP
```

Health check: `GET https://<api-host>/api/v1/health` → `db: up`, `redis: up`.

## 4. Vercel (frontend)

**Root directory (required).** The Next.js app lives in `frontend/`, not the repo root. If this is wrong, the build fails with:

`ENOENT: no such file or directory, open '/vercel/path0/package.json'`

1. Vercel Dashboard → your project → **Settings** → **General**
2. **Root Directory** → set to `frontend` → Save
3. Redeploy (Deployments → ⋯ → Redeploy)

When linking from CLI, run `vercel link` from inside `frontend/` so the root directory is set automatically.

```bash
cd frontend
vercel link
vercel env pull .env.local
```

Set in Vercel project settings (Environment Variables) — or use `frontend/vercel.json` for `NEXT_PUBLIC_API_URL`:

| Variable | Value |
|----------|-------|
| `NEXT_PUBLIC_API_URL` | `https://new-code-fin-api.fly.dev` |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | **Required** — from Clerk dashboard |
| `CLERK_SECRET_KEY` | **Required** — from Clerk dashboard |
| `NEXT_PUBLIC_BILLING_CONTACT_EMAIL` | optional — shown when Stripe not configured |

Deploy: push to main or `vercel --prod`.

**Production URL:** `https://quorum.intelliforge.tech` (custom domain on Vercel; project name: `quorum`).

Set `NEXT_PUBLIC_SITE_URL=https://quorum.intelliforge.tech` in Vercel production env. Ensure Fly `CORS_ORIGINS` and Clerk allowed origins include this domain.

```bash
cd frontend
vercel link --project quorum --scope girish-hiremaths-projects
vercel env add NEXT_PUBLIC_SITE_URL production   # e.g. https://runquorum.app
vercel deploy --prod
```

## 5. Watchlist autopilot cron

`watchlist_autopilot_task` is **not** auto-scheduled on Fly. Pick one:

**A. Internal API cron** (recommended if API stays warm):

```bash
curl -X POST "https://<api>/api/v1/internal/cron/watchlist-autopilot" \
  -H "X-Cron-Secret: $CRON_SECRET"
```

Schedule via GitHub Actions, cron-job.org, or Fly scheduled machine hitting this URL daily (e.g. 02:00 UTC).

**B. Arq cron** — uncomment `cron_jobs` in `quorum/workers/settings.py` (worker must run 24/7).

**C. Fly scheduled machine** — see comments in `fly.worker.toml`.

## 5b. Neon compute cost (autosuspend)

Neon bills **compute-hours**, not storage. A ~56 MB database can bill $39/mo if its
compute never suspends. The compute only suspends when **zero client connections are
open** and no query has arrived for the autosuspend window — so any always-on
connection or any polling query pins it at 100% uptime.

The autosuspend window is already at its floor and is **not** the lever: the
`new-fin-agent` endpoint runs `suspend_timeout_seconds: 300`, and the `launch_v3`
plan rejects anything shorter (60s and 120s both return *"suspend interval is too
short for your plan"*). So the only way to burn compute-hours is for the app to keep
the compute awake. Two things must hold:

1. **Health checks must not query the DB.** `fly.toml` polls `/api/v1/health/live`
   (process liveness, no DB/Redis). The deep `/api/v1/health` runs `SELECT 1` — never
   put it behind a timer, uptime monitor, or load-balancer check. A 30s probe against
   a 300s suspend window means the compute can *never* reach idle.
2. **No pool holds an idle connection.** When `DATABASE_URL` points at Neon, the
   SQLAlchemy engine uses `NullPool` and the LangGraph checkpointer pool runs
   `min_size=0` — both drain to zero between requests. Override with
   `DATABASE_SERVERLESS=false` only on a dedicated (non-metered) Postgres.

Inspect the live state with the Neon CLI (`neonctl` v3 dropped `endpoints`; use the
authenticated passthrough). On Git Bash prefix `MSYS_NO_PATHCONV=1` or the leading
`/` gets rewritten to a Windows path:

```bash
neonctl api /projects/lucky-king-10086082/endpoints    # current_state, last_active
neonctl branches list --project-id lucky-king-10086082  # compute_time_seconds
```

`current_state: idle` with a stale `last_active` is the healthy steady state. If
`last_active` keeps advancing with no traffic, something is polling the DB.

Extra **branches** each get their own billable compute — delete stale ones
(`neonctl branches list`). This project has only the `production` branch.

## 6. Post-deploy smoke

```bash
# Local env check (uses DATABASE_URL / keys from shell)
python scripts/preflight_production.py

# Remote health (Fly API)
python scripts/preflight_production.py --api-url https://new-code-fin-api.fly.dev

# Playwright against deployed Vercel + Fly (public pages + API auth guards)
cd frontend && npm run test:e2e:deployed
```

### Verify LLM routing actually resolves (health will not tell you)

`GET /api/v1/health` reporting `llm: "live"` only means the stub flags are unset. It does
**not** call a model, so it stays green while every route in the tier table points at a
retired model — which is exactly the outage of 2026-09-08. Check inside the deployed app:

```bash
fly ssh console -a quorum-worker -C "python -c \"from quorum.agents.llm_tiers import resolve_tier; [print(t, resolve_tier(t).provider, resolve_tier(t).model) for t in ('fast','standard','premium')]\""
```

Expected (2026-12-10): `fast anthropic claude-haiku-4-5`, `standard anthropic claude-haiku-4-5`,
`premium anthropic claude-sonnet-5`. A `stub` provider means no key resolved.

To prove a key actually works, make one real call (~$0.01):

```bash
fly ssh console -a quorum-worker -C "python -c \"
from quorum.agents.llm_gateway import gateway_for_node, build_messages
from quorum.agents.schemas import PortfolioManagerOutput
g = gateway_for_node('portfolio_manager')
o = g.structured(PortfolioManagerOutput, build_messages('PM. Structured only.','Ticker AAPL. Trader proposes buy. Give a rated decision.'), context={'ticker':'AAPL','agent':'portfolio_manager'})
print('OK', g.provider, g.model, o.rating, round(g.usage.cost_usd,5))\""
```

### Database roles: the app must not bypass Row-Level Security

**This is not checkable from the migrations, and the schema is inert if it is wrong.**
PostgreSQL exempts superusers and `BYPASSRLS` roles from RLS entirely; `FORCE ROW LEVEL
SECURITY` extends enforcement to the table *owner*, not to a superuser or a `BYPASSRLS`
role. Neon's `neondb_owner` has `BYPASSRLS`, so an app connected as it sees every org.

Two roles:

| Role | Used by | Rights |
|------|---------|--------|
| `neondb_owner` (owner) | Alembic, via `MIGRATION_DATABASE_URL` | Owns the schema; bypasses RLS |
| `quorum_app` | API and worker, via `DATABASE_URL` | DML on tenant tables under RLS; `audit_logs` SELECT/INSERT only; owns the LangGraph `checkpoint*` tables; CREATE on `public` (LangGraph's `setup()` needs it) |

Migration 020 creates `quorum_app` with `NOLOGIN` and no password. Enable it once per
environment, with a generated password that goes only into Fly secrets:

```bash
neonctl psql <branch> --project-id <project> --role-name neondb_owner -- \
  -c "ALTER ROLE quorum_app LOGIN PASSWORD '<generated>'"
```

Create the role with SQL (migration 020), not from the Neon console or `neonctl roles
create`: Neon makes those roles members of `neon_superuser`, which has `BYPASSRLS`, and a
member can `SET ROLE` to it. Migration 020 refuses to run if a `quorum_app` already exists
that has `SUPERUSER` or `BYPASSRLS`, or is a member of a role that does.

Verify from the running app (the machine's `DATABASE_URL`):

```sql
SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;
-- expect: quorum_app | f | f
SELECT set_config('app.current_org_id', gen_random_uuid()::text, false);
SELECT count(*) FROM analysis_runs;   -- expect 0: an unknown org sees nothing
```

CI runs the backend tests and the E2E journeys connected as `quorum_app` (migrations run as
the superuser), so a query issued without org context returns nothing there and fails a
test. Local `docker compose` connects as a superuser; set `DATABASE_URL` to `quorum_app`
(after enabling its login as above) to reproduce CI.

Manual checklist:

1. `GET /api/v1/health` → ok
2. Confirm live mode: no `QUORUM_LLM_STUB` secret; no `QUORUM_INGESTION_STUB` in fly env;
   then run the verification blocks above — health alone does not cover either
3. Worker running: `fly machine list -a quorum-worker`
4. Create analysis run for `AAPL` → reaches **awaiting review** at PM (HITL), no stub banner
5. **Generate report** → **Download** returns HTML (R2 optional; API serves when unconfigured)
6. Optional: seed flywheel demo data — see below

### Seeding the demo journal in production

`scripts/seed_demo_journal.py` locally seeds an org with slug `demo` against `DATABASE_URL`. In production two things differ:

- **No `demo` org** — orgs use Clerk-generated slugs. List them and pass the target explicitly: `--org-slug <clerk-slug>`.
- **`scripts/` is not in the Fly image** (`/app` has only the installed package), so `fly ssh … python scripts/…` fails. Run against Neon **locally** with the prod `DATABASE_URL`, or ship the script to the machine first:

```bash
# 1. Find the org slug (Clerk-generated). List them from the running machine:
fly ssh console -a new-code-fin-api -C \
  'python -c "import asyncio;from sqlalchemy import select;from quorum.config import get_settings;from quorum.domain.models import Organization;from quorum.infra.db import get_session_factory
async def m():
    async with get_session_factory(get_settings())() as s:
        [print(slug,name) for slug,name in (await s.execute(select(Organization.slug,Organization.name))).all()]
asyncio.run(m())"'

# 2. Ship the script (scripts/ is not in the image) and run it — --dry-run first.
B64=$(base64 -w0 scripts/seed_demo_journal.py)
fly ssh console -a new-code-fin-api -C \
  "sh -c \"printf '%s' '$B64' | base64 -d > /tmp/seed.py && python /tmp/seed.py --org-slug <clerk-slug> --dry-run\""
```

The script is idempotent (fixed UUIDs) — re-running will not duplicate. Lessons embed via `gemini-embedding-001`; they fall back to stub vectors only if `GOOGLE_API_KEY` is unset.

### Production guardrails (APP_ENV=production)

API and worker **fail startup** if:

- `QUORUM_LLM_STUB` or `QUORUM_INGESTION_STUB` is set
- No LLM provider keys (stub LLM mode)
- Clerk auth not configured
- `CORS_ORIGINS` is empty

Set CORS to the **canonical custom domain the browser actually loads** (`https://quorum.intelliforge.tech`). Missing this is the #1 cause of `Disallowed CORS origin` (HTTP 400, no `access-control-allow-origin`) blocking every API call. Include the raw Vercel URL too if you still hit previews via it — comma-separated, no spaces, no trailing slash:

```bash
fly secrets set CORS_ORIGINS='https://quorum.intelliforge.tech,https://quorum-girish-hiremaths-projects.vercel.app' -a new-code-fin-api
```

Verify after deploy (should return `200` and echo `access-control-allow-origin`):

```bash
curl -si -X OPTIONS https://new-code-fin-api.fly.dev/api/v1/analysis/runs \
  -H 'origin: https://quorum.intelliforge.tech' \
  -H 'access-control-request-method: POST' | grep -i 'access-control-allow-origin'
```

### Enable live LLM + real market data (one-time)

```bash
# Remove stub overrides from Fly secrets and redeploy without ingestion stub env
fly secrets unset QUORUM_LLM_STUB -a new-code-fin-api
fly secrets unset QUORUM_LLM_STUB -a quorum-worker
fly deploy -c fly.toml
fly deploy -c fly.worker.toml
fly machine start $(fly machine list -a quorum-worker -q | head -1) -a quorum-worker
```

## 7. Rollback

```bash
fly releases -a new-code-fin-api
fly deploy -c fly.toml --image <previous-image-ref>
```

Alembic downgrade only when migration is reversible — prefer forward-fix migrations.
