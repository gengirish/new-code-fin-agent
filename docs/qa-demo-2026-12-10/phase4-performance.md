# QA demo fixes, Phase 4: performance and production readiness (D8, D15)

Branch `fix/qa-demo-2026-12-10`. Nothing was pushed or deployed. No production env var, Fly setting, Neon setting or Clerk setting was changed, and no request was sent to production. Every number below was measured against the local stack: Postgres and Redis in Docker, the API under uvicorn, and the stub graph.

## Summary

- **The API code is not where the 4–35 s goes.** Locally, every endpoint answers in 1–11 ms when warm. The one code hotspot is the first `/interrupt` read after a process starts (76–123 ms, while the graph runtime opens).
- **The production delay comes from the network and from waking services.** Each request makes 6–11 sequential database round trips. Fly runs in `sin`, and the Neon region is not recorded anywhere in the repo. If Neon sits in another region, the round trips alone cost about 2–2.4 s per request (table 2). Add a Neon resume after 5 minutes idle, then multiply by the 3–4 fetches a page makes, and you are in the observed range.
- **Fixed in code:**
  - The held run's `/interrupt` was polled every 5 s and fetched twice. It is now fetched once and cached on both sides.
  - Independent fetches now run in parallel.
  - A finished run's claims and timeline can be cached by the browser.
  - The Clerk org sync no longer runs twice per page load.
- **Proposed, not applied:** Fly and Neon settings for demo day, a warm-up script to run before the demo, and the steps to move Clerk to production keys. The Clerk recommendation is to wait until after the demo (see below).

## 1. Latency per endpoint (local)

Cold means the first request to that endpoint after a fresh API start. Warm means the median of the next 5 requests. Each value is the median of 3 fresh starts, in ms. "Before" is `b65a372^^^` (pre-Phase 4); "after" is `b65a372`.

| Page | Endpoint | Cold before | Warm before | Cold after | Warm after |
|---|---|---:|---:|---:|---:|
| Overview | `GET /health` (deep) | 5.7 | 3.0 | 5.6 | 3.1 |
| Overview | `GET /health/live` | 0.8 | 0.7 | 0.7 | 0.7 |
| All pages | `GET /auth/me` | 6.1 | 4.3 | 7.0 | 4.2 |
| War Room | `GET /analysis/runs` | 9.2 | 9.3 | 7.7 | 5.2 |
| War Room | `GET /watchlists/alerts` | 9.6 | 9.4 | 6.1 | 4.2 |
| Run page | `GET /analysis/runs/{id}` | 8.3 | 5.0 | 5.1 | 4.3 |
| Run page | `GET …/claims` | 11.1 | 8.1 | 7.9 | 7.0 |
| Run page | `GET …/timeline` | 8.9 | 6.2 | 7.7 | 5.6 |
| HITL review | `GET /analysis/runs/{id}` | 5.6 | 4.8 | 4.2 | 4.1 |
| HITL review | `GET …/interrupt` | **122.9** | 9.2 | **76.1** | 5.1 |
| Journal | `GET /journal/decisions` | 77.6* | 6.6 | 74.0* | 5.6 |
| Journal | `GET /journal/calibration` | 9.0 | 5.6 | 8.9 | 5.7 |
| Settings | `GET /billing/usage` | 8.2 | 5.4 | 7.6 | 4.9 |
| Settings | `GET /admin/audit-log` | 7.2 | 5.3 | 5.9 | 4.1 |
| Watchlists | `GET /watchlists` | 5.4 | 5.4 | 4.8 | 4.0 |
| Decision detail | `GET /journal/decisions/{id}` | 8.8 | 6.9 | 6.5 | 5.3 |

\* This is the first request the process serves, so it includes connection-pool start-up, not the endpoint itself.

After the fix, `/interrupt` is read from the checkpoint once per run per API process. Repeat reads come from a process-local cache, and the browser no longer polls it.

## 2. Database round trips per request, and the floor they set in production

Counted in process with an SQLAlchemy `before_cursor_execute` listener, at steady state. Every statement is one network round trip to Postgres. The floors show what the round trips alone cost at three RTTs:

- 2 ms: same region.
- 60 ms: a neighbouring region.
- 220 ms: Singapore to us-east.

They exclude the Neon resume and TLS handshakes.

| Page | Endpoint | Round trips | @ 2 ms | @ 60 ms | @ 220 ms |
|---|---|---:|---:|---:|---:|
| Overview | health (deep) | 1 | 0.00 s | 0.06 s | 0.22 s |
| Overview | health (live) | 0 | 0.00 s | 0.00 s | 0.00 s |
| All pages | auth/me | 6 | 0.01 s | 0.36 s | 1.32 s |
| War Room | runs list | 8 | 0.02 s | 0.48 s | 1.76 s |
| War Room | alerts | 7 | 0.01 s | 0.42 s | 1.54 s |
| Run page | run | 7 | 0.01 s | 0.42 s | 1.54 s |
| Run page | claims | 11 | 0.02 s | 0.66 s | 2.42 s |
| Run page | timeline | 9 | 0.02 s | 0.54 s | 1.98 s |
| HITL review | interrupt | 9 | 0.02 s | 0.54 s | 1.98 s |
| Journal | decisions | 10 | 0.02 s | 0.60 s | 2.20 s |
| Journal | calibration | 9 | 0.02 s | 0.54 s | 1.98 s |
| Settings | billing usage | 9 | 0.02 s | 0.54 s | 1.98 s |
| Settings | audit log | 7 | 0.01 s | 0.42 s | 1.54 s |
| Watchlists | watchlists | 7 | 0.01 s | 0.42 s | 1.54 s |
| Decision detail | decision | 10 | 0.02 s | 0.60 s | 2.20 s |

About 5 of each endpoint's round trips are fixed overhead: auth lookup, org lookup, membership, `SET app.current_org_id`, and transaction begin and commit. Cutting that overhead is the largest code-side lever left. It is listed under follow-ups, not done here.

**Check this first (one read-only command, for you to run):** `neonctl projects get lucky-king-10086082` shows the Neon region.

- If it is not `aws-ap-southeast-1` (Singapore, next to Fly `sin`), table 2's 220 ms column is your production floor, and co-locating the two is the biggest single win.
- If it is Singapore, the remaining cost is the Neon resume.

## 3. What changed in code (D8)

| Commit | Change | Test |
|---|---|---|
| `a26b122` | `perf(hitl)`: `quorum/services/interrupt_cache.py` caches the interrupt summary while a run is `awaiting_review`. The summary is frozen in that state. The cache keeps 256 entries for 15 min, and `resume_run` invalidates the entry. | `tests/test_interrupt_cache.py` |
| `e612745` | `perf(api)`: `/claims` and `/timeline` send `Cache-Control: private, max-age=300` and `Vary: Authorization`, only once the run is completed or failed. Runs still in progress are never cached. | `tests/test_run_cache_headers.py` |
| `b65a372` | `perf(ui)`: `/interrupt` polling removed (one fetch, `staleTime: Infinity`). Claims and timeline start in parallel with the run fetch. Settings' billing and audit queries no longer wait on `/auth/me`. The Clerk org sync is deduplicated: `ClerkOrgBootstrap` depends on primitives, and `syncAuthOrg` coalesces in-flight calls. | `e2e/specs/perf-fetches.spec.ts` (`/interrupt` called once in 11 s; claims and timeline requested while the run is held) |
| `f0761e8` | Measurement scripts (section 7). | Run locally; output above. |
| `6b9930a` | `scripts/warmup.sh`; the perf spec is added to `test:e2e:smoke`. | Run against the local stack: all 200. A deliberately unreachable URL exits 1. |
| `d8a409f` | D15: Clerk development-key warning and pre-deploy preflight (section 6). | `tests/test_clerk_keys.py` |

On the duplicate `/interrupt` fetch: the cause was effect and query dependencies plus the 5 s `refetchInterval`, not StrictMode. React StrictMode double-invokes effects only in `next dev`; the production build fetched twice because of the query configuration.

## 4. Proposed Fly and Neon changes (not applied)

`fly.toml` already has `min_machines_running = 1`, so one API machine stays up and Fly cold start is not the main cost. The proposals:

```toml
# fly.toml — API (new-code-fin-api). PROPOSED for demo day; not applied.
[http_service]
  auto_stop_machines = "off"     # was "stop": belt and braces for the demo window
  auto_start_machines = true
  min_machines_running = 1       # unchanged

  [http_service.concurrency]     # new: start a second machine instead of queueing
    type = "requests"
    soft_limit = 20
    hard_limit = 50
```

- **Revert after the demo.** With `auto_stop_machines = "off"`, an extra machine that autoscaling starts keeps running until someone stops it.
- **Leave the health check on `/health/live`.** Pointing it at the deep check would pin Neon at 100% uptime (DEPLOY.md §5b).
- **Neon autosuspend (no file change; Neon console or `neonctl`).** The `new-fin-agent` endpoint suspends after 300 s idle, the plan's floor. For the demo window, either:
  - (a) temporarily disable autosuspend on the endpoint, and re-enable it after (this costs compute-hours only for those hours); or
  - (b) leave it, and run `scripts/warmup.sh` 5–10 minutes before the demo and again between segments longer than 5 minutes.

  (b) needs no settings change; (a) is more robust. Your call.
- **Region.** If Neon is not in Singapore (section 2), either move Fly `primary_region` to the Neon region, or move Neon to `aws-ap-southeast-1`. The second keeps the API near Indian users but means a Neon project migration. Not something to do the day before a demo.
- **Worker (`fly.worker.toml`).** No change proposed. It runs `restart = always`, and whether its Arq pool holds a Neon connection open is a cost question (DEPLOY.md §5b), not a latency one.

## 5. Warm-up script

```bash
API_URL=https://new-code-fin-api.fly.dev \
FRONTEND_URL=https://quorum.intelliforge.tech \
QUORUM_TOKEN=<Clerk session JWT or API key> \
DEMO_RUN_ID=ed3483aa-44fa-49db-b419-a1d0e3727775 \
scripts/warmup.sh
```

What it does, in order:

1. Wakes the Fly machine with `/health/live`.
2. Wakes Neon with `/health`, retried up to 5 times.
3. GETs every endpoint the demo pages load, and then the pages themselves, twice.

It sends GET requests only. It never creates, approves or resumes a run, so it costs no LLM credits. Without `QUORUM_TOKEN` it warms only the public endpoints and pages. It exits 1 if anything fails to answer. I have run it only against the local stack.

## 6. Clerk production keys (D15): steps, not done

**Today:** production runs on a Clerk development instance (`pk_test_…`). That shows the "Development mode" badge and is capped for users.

**Added in `d8a409f`:**

- The API logs a warning at startup in production when a Clerk value is a development one. It does not refuse to start, because that would take the API down today.
- `scripts/preflight_clerk_keys.py` is the hard gate: it exits 1 and never prints key values. Run it against a local env file or the current shell.

**Recommendation: do not switch before the 10/12 demo.** A production Clerk instance has new user and org IDs. Quorum keys data on `users.clerk_user_id` and `organizations.settings->>'clerk_org_id'`, so after the switch every existing run and decision, including demo run `ed3483aa…`, is unreachable until it is remapped. Remapping writes to production data.

Steps, in order, for after the demo:

1. **Clerk dashboard:** create the production instance, cloning the development instance's settings (orgs enabled, sign-in methods, session token claims).
2. **DNS:** add the CNAMEs Clerk lists for `quorum.intelliforge.tech`: Frontend API `clerk.`, Account Portal `accounts.`, and the email records `clkmail.`, `clk._domainkey.` and `clk2._domainkey.`. Wait for Clerk to verify them and issue certificates.
3. **Social sign-in:** if Google or another OAuth provider is enabled, create Quorum's own OAuth credentials. Production instances do not use Clerk's shared ones.
4. **Allowed origins and redirects:** add `https://quorum.intelliforge.tech` to the instance's allowed origins and redirect URLs.
5. **Webhooks:** `.env.example` documents `CLERK_WEBHOOK_SECRET`. If a webhook endpoint is registered on the development instance, register it again on production and take the new signing secret.
6. **Remap IDs (needs your approval; production write):**
   - write a mapping script from old to new `clerk_org_id`/`clerk_user_id`, and run it `--dry-run` first;
   - users must sign up again on the production instance, because Clerk cannot migrate users between instances without its user import;
   - alternatively, import users with Clerk's user import (Backend API `POST /v1/users` with external IDs), then map.

   This is a product decision: remap, or start fresh orgs.
7. **Set secrets.** These are the env changes; you make them:
   - Fly `new-code-fin-api`: `CLERK_SECRET_KEY=sk_live_…`, `CLERK_JWKS_URL=https://clerk.quorum.intelliforge.tech/.well-known/jwks.json`, and `CLERK_JWT_ISSUER=https://clerk.quorum.intelliforge.tech` if you set it. Unset `CLERK_JWT_KEY`, or replace it with the production PEM.
   - Vercel (Production): `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_live_…` and `CLERK_SECRET_KEY=sk_live_…`.
   - `CLERK_WEBHOOK_SECRET`, if used.
8. **Preflight:** run `python scripts/preflight_clerk_keys.py <env file>` against the new values. It must print `ok`.
9. **Redeploy both:** the Vercel rebuild inlines the `NEXT_PUBLIC_*` value; Fly restarts to read the new secrets. Then sign in, check `/auth/me`, and confirm the startup log has no "Clerk development key" warning.

## 7. Scripts and tests created in Phase 4 (kept)

| Path | Purpose |
|---|---|
| `quorum/services/interrupt_cache.py` | Process-local cache for frozen interrupt summaries |
| `quorum/infra/clerk_keys.py` | Clerk development-key detection |
| `scripts/seed_latency_fixture.py` | Seeds a local org with one completed and one review-held stub run; prints a fixture JSON. Refuses non-local DBs. |
| `scripts/measure_latency.py` | Cold and warm GET timings per endpoint and per page. Refuses non-local URLs unless `--allow-remote`; GETs only. |
| `scripts/count_db_roundtrips.py` | SQL statements per request, in process, against a local DB only |
| `scripts/warmup.sh` | Pre-demo warm-up, GETs only |
| `scripts/preflight_clerk_keys.py` | Pre-deploy gate against Clerk development keys |
| `tests/test_interrupt_cache.py` | Only `awaiting_review` is cached; TTL and size bound; a second `/interrupt` call skips the checkpoint |
| `tests/test_run_cache_headers.py` | Cache headers only on terminal runs |
| `tests/test_clerk_keys.py` | Detection, startup warns but does not raise, preflight exit codes, no secret echo |
| `frontend/e2e/specs/perf-fetches.spec.ts` | One `/interrupt` fetch; parallel claims and timeline |
| `frontend/e2e/fixtures/war-room-qa.ts` | Gains the `/interrupt` mock |

## 8. Verification

| Check | Result |
|---|---|
| `ruff check quorum tests` plus the new scripts | clean |
| `pytest tests/` (local Postgres and Redis) | 643 passed |
| `tsc --noEmit` (frontend) | clean |
| `npm run test:unit` | 32/32 |
| `npm run test:e2e:smoke` (now includes `perf-fetches`), against a local API on :59999 seeded by `scripts/e2e_prepare.py` | 34/34 |
| `npm run lint` | not run: the frontend has no ESLint config, and `next lint` stops at its interactive setup prompt. This was already the case before this branch. |

The smoke suite mixes mocked specs and specs that need a live API. Run it with the seeded tokens and a matching API URL: `set -a; . frontend/.env.e2e.local; set +a; export NEXT_PUBLIC_API_URL=<api>`. The mocked fixtures read `NEXT_PUBLIC_API_URL` at test time to know which URL to intercept.

## 9. Follow-ups (not done)

- Cut the fixed per-request overhead: about 5 round trips for auth, org, membership and RLS context. Options: one CTE for user, org and membership, or a short-TTL cache of the auth lookup keyed by token subject.
- Add an ANN index on `evidence.embedding` and `lessons.embedding` (CLAUDE.md lists this as outstanding). It does not affect the pages measured here.
- **Before the PR, the branch needs a rebase.** It was cut from `c165cdc` and is 19 commits behind `main`. `main` has added migrations `014`–`017` on top of `011`, so this branch's `012_claim_evidence_fallback` would create a second Alembic head. It must be re-chained after `017`, as `018`. I will do that as part of the final handover, not now.
