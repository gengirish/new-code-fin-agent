# QA demo fixes, Phase 3: demo hygiene (D5, D6, D7, D11, D12, D14, D16) and fallback refs

Branch `fix/qa-demo-2026-12-10`. Nothing was pushed or deployed, and nothing touched production data. Migration 012 was applied to the local throwaway database only.

## Commits

| Commit | Defect | Change |
|---|---|---|
| `bac8c58` | D2 follow-up | Fallback refs are labelled apart from citations: `claims.evidence_fallback` (migration 012), returned by `/claims`. The trust panel reads "Claims citing evidence: N/M · K with a fallback ref", a fallback claim reads "1 fallback ref", and the provenance drawer explains it. |
| `2e73350` | D6 | `/timeline` and SSE `agent_step` events carry the step's `completed_at` (ISO 8601 UTC). The feed renders it in IST as `HH:mm:ss`, sorted by `step_order`. A missing or date-only value shows "—". `/timeline` is parsed with Zod. |
| `2bfa092` | D5, D12 | Previous runs: a "Hide failed runs" toggle (on by default; `include_failed=false` filters on the server, never deletes). Failed runs show a short message, with the raw error behind a collapsed Details toggle shown to admins only. Pages of 20. The header reads "141 runs in your org · 6 completed". |
| `a291c89` | D12 | The org name follows Clerk: a sync that carries the Clerk name replaces the placeholder "Organization <id>", and a call without a name never reverts it. The billing card is labelled "Completed runs (billed)". |
| `683498d` | D7 | Watchlists and Journal show skeletons until their fetch resolves. A count renders only after success. A failed fetch shows an error with Retry. |
| `c37c050` | D7 class | Previous runs no longer says "No runs yet" before sign-in. |
| `0f765b4` | D11 | Env values are trimmed at read time (`envUrl` / `envValue`), and the Overview docs link uses `getApiUrl()`. |
| `ab38a3d` | D14 | `convictionDisplay()` derives both labels. A pending decision shows "—" and no band. The trust band reads "Low/Medium/High evidence quality". |
| `da3484a` | D16 | Ticker input: label, `required`, uppercase as typed, `pattern=^[A-Z0-9.\-&]{1,20}$`, Zod `TickerSchema`. Run analysis is disabled while the input is empty or invalid. `ButtonLink` replaces every button nested in a link (journal, alerts, pricing, settings). |
| `f307cfa`, `fb9435c`, `93e0c34` | tests | Mocked Playwright specs, fixture, before/after screenshots, and service workers blocked in the mocked specs. |

## Definitions (D12)

- **"N runs in your org"** (War Room) counts every `analysis_runs` row of any status: completed, awaiting review, failed, pending. The header names the completed subset next to it, from the new `status_counts` field.
- **"Completed runs (billed)"** (Settings) counts usage records, which are written only when a run completes (`_finalize_run`). Failed and in-review runs are not billed.
- **Org display name:** Clerk is the source of truth. The database copy now follows it on the next `/auth/sync-org`.

## Action for you (D11)

Fix the Vercel production value yourself; I did not touch it:

- `NEXT_PUBLIC_API_URL` (Production): re-enter it as exactly `https://new-code-fin-api.fly.dev`, with no trailing newline or slash. Redeploy afterwards, because `NEXT_PUBLIC_*` values are inlined at build time.
- While you're there, check the other `NEXT_PUBLIC_*` values for the same trailing CRLF: `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_POSTHOG_HOST`, `NEXT_PUBLIC_POSTHOG_KEY` and `NEXT_PUBLIC_BILLING_CONTACT_EMAIL`. The code now trims them anyway.

## Deploy note: migration 012

`claims.evidence_fallback` is additive (`BOOLEAN NOT NULL DEFAULT false`), with no backfill and no RLS change. The API reads the column, so **`alembic upgrade head` must run before the new API serves traffic**, as the runbook already requires. Rows written before 012 read as `false`; for those runs the flag is unknown, not "cited". It was tested locally only.

## Screenshots (`screenshots/`, mocked API; before = commit `c002489`)

| Before | After | Shows |
|---|---|---|
| `d5-previous-runs-before.png` | `d5-previous-runs-after.png`, `d5-previous-runs-failed-shown-after.png` | Raw traceback/403 → hidden by default; short messages; admin Details; pages of 20; honest count |
| `d6-d14-run-completed-before.png` | `d6-d14-run-completed-after.png` | Step times from `completed_at` (07:30:03 …, "—" when missing); "Moderate conviction" + "Low evidence quality"; fallback ref labels |
| `d14-run-pending-before.png` | `d14-run-pending-after.png` | Before: 0% + "Medium confidence band". After: "—" with no band |
| `d7-journal-loading-before.png` | `d7-journal-loading-after.png` | "0 recorded theses" while loading → skeletons |
| `d16-ticker-form-empty-before.png` | `d16-ticker-form-empty-after.png` | Label, hint, disabled Run analysis |

D11 and D12 have no screenshot: they are covered by unit and pytest tests.

## Verification

- Backend: `pytest tests/` gives **632 passed**. The last xfail (the D6 repro) is now a normal test. `ruff check` and `ruff format --check` are clean.
- Frontend: `tsc --noEmit` OK. `npm run test:unit` gives **32 pass, 0 todo**.
- Playwright (mocked, against a production build on :3100): `war-room-qa`, `loading-states`, `journal-thesis` and `journal-unscored` pass **75/75 across 5 repeats**.
- Not run: the non-mocked e2e journeys (alerts, pricing, settings, war-room). They need a live API and stack. The `ButtonLink` change touched those pages, but only the markup.
- `npm run lint` still has no ESLint config. This was already the case on `main`.

**Harness finding:** the app's Serwist service worker re-issues API fetches once it is active, and `page.route()` cannot answer them. That caused intermittent "Failed to fetch" in mocked specs. Mocked specs now set `serviceWorkers: "block"`. Any future mocked spec needs the same.

## Scripts, helpers and tests added (kept)

- **Backend tests:** `tests/test_step_timestamps.py`, `tests/test_runs_list_filter.py`, `tests/test_org_display_name.py`. Fallback-flag cases were added to `tests/test_evidence_prompting.py` and `tests/test_claims_integrity.py`.
- **Backend code:** `quorum/domain/timestamps.py` and `alembic/versions/018_claim_evidence_fallback.py` (written as `012`; renumbered to `018` when `main` was merged in).
- **Frontend helpers:** `lib/step-time.ts`, `lib/run-errors.ts`, `lib/loading.ts`, `lib/env.ts`, `lib/conviction.ts`, `lib/ticker.ts` and `components/ui/skeleton.tsx`.
- **Frontend unit tests:** `tests/unit/run-errors.test.ts`, `loading.test.ts`, `env.test.ts`, `conviction.test.ts` and `ticker.test.ts`. `d6-step-timestamps.test.ts` and `claims.test.ts` were extended.
- **Playwright:** `e2e/specs/war-room-qa.spec.ts`, `e2e/specs/loading-states.spec.ts` and `e2e/fixtures/war-room-qa.ts`. All are in `test:e2e:smoke`.
- **Screenshot script:** `scripts/qa-phase3-screenshots.ts`.

## Judgment calls to review

- **D14 copy:** besides the single mapping and hiding the band while pending, the trust band is relabelled from "… confidence band" to "… evidence quality". Two scales both called "confidence" were the contradiction QA saw. Easy to revert if you prefer the old wording.
- **D5 admin-only details** are gated in the UI. The API still returns `error_message` to any org member, as before. Redacting it in the API is a small follow-up if raw errors must not reach viewers at all.
- **D5 classifier** maps 403/401, validation, 429, 404/410, timeout and data-source errors. Anything else reads "Run failed — unexpected error".
