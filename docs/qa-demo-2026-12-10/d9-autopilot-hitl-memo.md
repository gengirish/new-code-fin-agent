# D9: Autopilot runs never complete. Decision memo

**Decision (10/12/2026): option (a), N = 24 h.**

**Status (10/12/2026): implemented on `feat/d9-autopilot-auto-approve`** (stacked on `fix/qa-demo-2026-12-10`), commits `b8f3bb3` (backend) and `10dfd14` (UI). Not merged, not deployed. The "what happens today" section below describes the code before that branch.

## What was built

- **Hourly sweep** (`autopilot_auto_approve_task`, Arq cron at minute 15). It finds runs with `source = 'watchlist_autopilot'` that have sat in `awaiting_review` for longer than `AUTOPILOT_AUTO_APPROVE_HOURS` (default 24), lets the real PM node decide, and stamps the decision `finalization_source = "autopilot_auto_approved"`. It approves at most `AUTOPILOT_AUTO_APPROVE_MAX_PER_SWEEP` (default 20) runs per org per hour. Setting the hours to `0` turns it off.
- **A person can still review during the window.** Whoever claims the run first wins, through a conditional `UPDATE … WHERE status = 'awaiting_review'`, so a human review and the sweep can never both finalise a run. If the PM step fails after the claim, the run is marked `failed`, not left `running`.
- **Audit:** a `HITL_REVIEW_SUBMITTED` row with no actor, `auto_approved: true`, `approval: "autopilot_auto_approved"`, `hours_waited` and the window, plus the usual `DECISION_FINALIZED` row.
- **Labels:**
  - the run page shows "Auto-approved after N h";
  - an autopilot run that is still waiting shows the IST time it will be auto-approved;
  - the Journal list and decision page show an "Auto-approved" badge;
  - the report and PDF banner say "AUTO-APPROVED … no human reviewed this decision";
  - the research record lists the reviewer as "auto-approved after N h (no human review)".
- **"Do this whatever you choose" items, both done:**
  - `analysis_runs.source` is now a column (migration 019).
  - The thesis-change alert runs after every finalisation, whether a person approved the run or the sweep did. The webhook fires only after the transaction commits. The old check straight after the pause, which could never fire, is gone.

### How the open questions were settled

I applied the memo's own recommendations. Each is a small change if you want it the other way.

| # | Question | What the branch does | To change it |
|---|---|---|---|
| 2 | Do auto-approved decisions count in calibration? | **Kept separate.** They are left out of the hit rate, rolling 30 d and per-horizon rates, and reported as an `auto_approved` cohort in `/journal/calibration` and MCP `get_calibration`. The Journal hit-rate hint says how many were kept out. Track-record decisions (`track_record_auto`) still count in that org's calibration. | `MACHINE_APPROVED_SOURCES` in `quorum/domain/approval.py` |
| 3 | The `awaiting_review` backlog (about 20 MSFT runs since 19/11) | **Untouched.** Migration 019 does no backfill, and the sweep only selects runs with a `source` and a `review_requested_at`, which pre-019 runs don't have. No production data changes. The demo run `ed3483aa…` is one of these runs, so it is never auto-approved. | A separate, reviewed backfill script, if you decide to expire or finalise them |
| 4 | Stub auto-resume label | **Fixed.** Stub runs are stamped `stub_auto_approved`, with dissent "Auto-approved in stub mode; no human review." instead of "Human-in-the-loop override." | n/a |

### Release steps (when you deploy this branch)

1. `alembic upgrade head` on Neon **before** the new API and worker start: `019_run_source_review_requested` adds two nullable columns and a partial index. The new code reads `analysis_runs.source`.
2. Deploy **both** the API and the worker. The sweep runs in the worker; the run fields and labels come from the API.
3. Optional: set `AUTOPILOT_AUTO_APPROVE_HOURS` (default 24) and `AUTOPILOT_AUTO_APPROVE_MAX_PER_SWEEP` (default 20) on the worker and the API. The API uses the hours only to show the "will auto-approve at" time.
4. Cost: each auto-approval is one premium-tier PM call. The first one lands about 24 h after the first nightly autopilot run following the deploy.

### Verification (local stub stack only; no prod access)

- `ruff`: clean.
- `pytest`: 818 passed, 15 of them new (`tests/test_autopilot_approval_unit.py`, `tests/test_autopilot_approval_db.py`).
- `tsc`: clean.
- Frontend unit tests: 35/35, 3 new.
- Playwright: 67/67, including 4 new mocked specs in `e2e/specs/autopilot-auto-approve.spec.ts`.
- Migration 019 downgrades and re-applies cleanly.

## What happens today

1. The nightly cron fires at 02:00 UTC, which is 07:30 IST (`quorum/workers/settings.py:72`). It enqueues one job per watchlist ticker.
2. Each job runs the full graph (`workers/tasks.py:139`). The graph always pauses before `portfolio_manager` for human review, so the run ends in `awaiting_review`.
3. The same job then checks for a thesis change straight away (`tasks.py:143`). That check returns nothing unless the run is `completed` (`services/alert_service.py:83`). It is never repeated later, not even when a person approves the run.
4. Nobody is told that a run is waiting: there is no review queue, email or badge. So no decision row is written, the Journal never gets an entry, and Alerts stays at 0.

Two facts limit what can be done:

- The only alert channel is one org-wide webhook (`ALERT_WEBHOOK_URL`, `config.py:70`). Nothing emails a user.
- Two auto-paths already exist:
  - **Stub-mode auto-resume** (`tasks.py:287`). It finalises through the human-override builder, which hard-codes "Human-in-the-loop override." as the dissent text (`analysis_hitl.py:64`). That label is wrong for a machine approval.
  - **`auto_finalize_run`** (`analysis_service.py:735`). It lets the real PM node decide and stamps the decision `finalization_source="track_record_auto"`, but only in the track-record org. Options (a) and (b) would generalise this path, not the stub one.

## Do this whatever you choose (about 1 day)

- **Run the alert check after every finalisation,** not only right after the graph pauses. Even a human-approved autopilot run never raises an alert today.
- **Store `source`** (`watchlist_autopilot`) on the run. Today it exists only in audit metadata, and every option needs to filter on it.

## Options

**(a) Auto-finalise after N hours, marked "auto-approved".**
- An hourly job finds autopilot runs that have been `awaiting_review` for more than N hours, using the real PM decision via a generalised `auto_finalize_run`.
- It stamps `finalization_source="autopilot_auto_approved"`, writes an audit row (`HITL_REVIEW_SUBMITTED`, no actor, `auto_approved: true`, `hours_waited`), and shows an "Auto-approved after N h" badge on the run, Journal entry, PDF and shared report.
- A person can still review during the N-hour window.
- **Cost:** alerts arrive N hours late, and each run adds one premium-tier PM call.

**(b) Autopilot skips HITL, marked "unreviewed".**
- The same worker job finalises right after the pause, stamped `autopilot_unreviewed`, with an "Unreviewed" label everywhere.
- **Gain:** alerts arrive the same morning.
- **Risk:** this weakens the "defensible, auditable" positioning, because machine-only decisions sit beside reviewed ones in the Journal and calibration unless they are filtered out.

**(c) Review queue with notifications.**
- A `/review` page lists every run in `awaiting_review`, with a count badge in the sidebar.
- A daily email digest goes to org admins (AgentMail), with notification preferences and an unsubscribe link.
- Keeps a human on every decision, but runs still never complete when nobody reviews, which is exactly the situation in the QA org.

## RICE

- **Reach:** autopilot runs per watchlisted ticker per quarter that end in a finalised decision. That is about 90 a quarter (one a day). For (c), I assumed 40% of runs get reviewed.
- **Impact:** 0.25 = minimal, 3 = massive.
- **Effort:** person-weeks, including tests and UI labels.

| Option | Reach | Impact | Confidence | Effort | **RICE** |
|---|---:|---:|---:|---:|---:|
| (a) Auto-finalise after N h | 90 | 2 | 80% | 1.0 | **144** |
| (b) Skip HITL, "unreviewed" | 90 | 1 (fast alerts, but costs trust) | 80% | 0.7 | **103** |
| (c) Review queue + notifications | 36 | 2 | 50% | 2.5 | **14** |

I'd lean towards (a): it scores highest, keeps a review window, and the audit trail says plainly that no human approved the decision. You could add the queue from (c) later; the two don't conflict. **The choice is yours.**

## Questions for you, whichever option you pick

1. **N** for option (a). 24 h means alerts arrive the next morning; 4 h means the same day.
2. **Calibration and the track record:** do auto-approved or unreviewed decisions count, or are they shown separately? I'd keep them separate.
3. **The backlog.** About 20 MSFT runs have sat in `awaiting_review` since 19/11.
   - Finalising them now would produce decisions dated today from evidence up to three weeks old.
   - I'd hide them, or mark them expired, rather than finalise them.
   - Either way it's a production data change, so it waits for your go-ahead.
4. **The stub auto-resume path:** move it to the same machine-approval label, so stub runs stop claiming a "Human-in-the-loop override."
