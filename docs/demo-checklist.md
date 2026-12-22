# Demo-day checklist: Quorum interim demo, 10/12/2026

Times are IST. Details for each item are in `docs/qa-demo-2026-12-10/`.

## Before the demo: release (you do these; nothing here has been done for you)

1. **Merge** the `fix/qa-demo-2026-12-10` PR into `main`.
2. **Migrate before you deploy.**
   - Production is at Alembic `017`. This release adds `018_claim_evidence_fallback`, an additive boolean column defaulting to `false`.
   - The new API and worker read `claims.evidence_fallback`, so if either starts before the migration, claim reads and writes fail.
   - Run `alembic upgrade head` first (DEPLOY.md runbook).
3. **Deploy the API and the worker.** The worker carries the D2/D3 claim fixes; the API alone is not enough.
4. **Fix the Vercel env value (D11).** Re-enter Production `NEXT_PUBLIC_API_URL` as exactly `https://new-code-fin-api.fly.dev`, with no trailing newline or slash. Then redeploy the frontend, because `NEXT_PUBLIC_*` values are baked in at build time.
5. **Clerk: keep the development keys for the demo** (your decision). The "Development mode" badge will show. The API logs one startup warning about it, which is expected and harmless.
6. **Optional, for snappier first loads** (proposals in `phase4-performance.md` §4):
   - Fly `auto_stop_machines = "off"` for the day.
   - Neon autosuspend off for the demo window.
   - Revert both afterwards.

## T−10 minutes: warm up

```bash
API_URL=https://new-code-fin-api.fly.dev \
FRONTEND_URL=https://quorum.intelliforge.tech \
DEMO_RUN_ID=ed3483aa-44fa-49db-b419-a1d0e3727775 \
scripts/warmup.sh
```

- **What it does:** wakes the Fly machine and Neon, then loads every demo page twice. It only sends GET requests; it never creates, approves or resumes a run.
- **Then, signed in, click through each page once:** War Room → run `ed3483aa…` → Journal → a decision → Watchlists → Settings. That warms the authenticated API calls.
  - The script can do this with `QUORUM_TOKEN`, but Clerk session tokens expire in about 60 s, and API keys are refused on most of these endpoints.
- **Run it again** if more than 5 minutes pass between demo segments, because Neon suspends after 5 minutes idle.

## What to demo

| Run | Show | Notes |
|---|---|---|
| `ed3483aa-44fa-49db-b419-a1d0e3727775` (MSFT, 09/12/2026) | Full analysis, debate, trust panel, the live human-review step | **Approving is your call, during the demo.** It runs the portfolio-manager step (one premium-tier LLM call). It can't be undone, and the review step won't be available to show again afterwards. |
| A completed MSFT run from the War Room's Previous runs | The post-decision view: conviction, Journal entry, research record PDF | Pick one before the demo; I couldn't, without read access to production. |

**Don't demo Indian tickers.** If you must, type `TATASTEEL.NS`, not `TATASTEEL` (see the limitations below).

## Known limitations (one line each)

| Area | What the audience may see | Why |
|---|---|---|
| Autopilot (D9) | Daily MSFT runs since 19/11 sit in "Awaiting review"; the newest Journal entry is 11/09; Alerts shows 0 | Autopilot runs stop for human review and nothing finalises them. Agreed fix: option (a), auto-finalise after 24 h, not built yet. |
| Indian tickers (D10) | Bare `TATASTEEL` showed made-up USD figures and "synthetic" sentiment | A bare NSE symbol has no live data, so the quote adapter substitutes labelled stub data. `.NS` gets live INR prices, but news and social may still be synthetic, and the run is marked "degraded". |
| Old runs' evidence (D2) | Runs from before this release show "0 evidence refs" on most claims | The cited ids were never stored by the old build, so they can't be recovered. New runs cite evidence, and placeholder refs are labelled "fallback ref". |
| Old lessons (D4) | Some lesson text still ends mid-word ("…the co.") | Old rows weren't rewritten, to avoid writing to production data. Bull and bear cases now render in full. |
| Journal stats (D1) | Hit rate differs from before (it was 24%) | Outcomes with missing benchmark or stub data are now "Unscored: No benchmark data" and excluded, not counted as misses. |
| Previous runs (D5) | Fewer runs listed than "N runs in your org" | Failed runs are hidden by default. The toggle shows them; nothing was deleted. |
| Step times (D6) | Some steps show "—" | Times are shown only when the step recorded a real completion time; older runs stored date-only values. |
| Counts (D12) | War Room "141 runs" vs Settings "Completed runs (billed)" | Different definitions: all runs vs completed, billed runs. Both are labelled. |
| Speed (D8) | The first click after idle can take a few seconds | Neon resumes from suspend, and each request makes 6–11 database round trips to Neon. Warm-up hides most of it. |
| Auth (D15) | Clerk "Development mode" badge | Production keys are deliberately postponed until after the demo; the steps are in `phase4-performance.md` §6. |
| Compliance | "Not investment advice" on every thesis view and PDF | By design. |

## If something goes wrong

- **A page spins for more than 15 s.** Re-run `scripts/warmup.sh` (without a token) and reload.
- **The run page loads but claims error.** The migration likely didn't run before the deploy (step 2). Run `alembic upgrade head` and restart the API.
- **The Overview "OpenAPI docs" link is broken.** The frontend is still on a build from before this release; this release trims the env value when it's read. Redeploy the frontend, and fix the Vercel value (step 4) so other consumers get a clean value too.
