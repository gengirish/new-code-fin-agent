# D9: Autopilot runs never complete. Decision memo

**Decision (10/12/2026): option (a), N = 24 h.** Not implemented in the QA demo branch; it is the agreed follow-up, with the "do this whatever you choose" items. Questions 2–4 below are still open.

**Status:** memo only; nothing is implemented. Code references are to `origin/main` at `a966c38`.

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
