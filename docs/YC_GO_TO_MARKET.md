# YC Go-to-Market Playbook

Operational guide for design-partner outreach, the 90-second demo, and fundraising metrics in PostHog.

---

## 1. Design-partner outreach

### Who to target

| Persona | Title examples | Firm size |
|---------|----------------|-----------|
| Primary | Head of Research, CIO, Lead Analyst | 2–50 people |
| Secondary | RIA principal, family office investment lead | $50M–$2B AUM |

Avoid: bulge-bracket banks, retail fintech, crypto funds (different compliance surface).

### Cold email (copy/paste)

**Subject:** 4-minute IC memo on AAPL — with citations?

Hi [First name],

I'm building Quorum — an AI research workflow for boutique firms that need **audit-ready equity theses**, not chatbot summaries.

It runs a full analyst → bull/bear debate → risk committee → PM decision, and **every claim links to a source span** (10-K line, news wire, price series). Decisions get tracked against outcomes over time.

Would you run your next 2–3 IC memos through it and tell me what's wrong? I'm looking for 3 design partners — 30 min onboarding, free for 8 weeks, you keep the reports.

Happy to send a 90-second screen recording, or we can do a live walkthrough on [TICKER they cover].

[Your name]

### LinkedIn DM (shorter)

Building Quorum — cited, debate-driven equity research for small funds/RIAs. Looking for 3 design partners to stress-test IC memos. 90s demo available. Worth 15 min?

### Call script (first 15 minutes)

1. **0–2 min** — Their workflow today: How long does a single-name IC memo take? Who reviews it?
2. **2–5 min** — Pain, through the compliance door (follow-ups in [COMPLIANCE_POSITIONING.md](COMPLIANCE_POSITIONING.md) §2):
   - "When your CCO asks why you bought X, what do you hand them?"
   - "How do you know whether your last 20 calls were right?"
   - "Is your team allowed to paste client holdings into ChatGPT?"
3. **5–10 min** — Live demo on *their* ticker (see §2 below). Do not feature-tour.
4. **10–13 min** — Ask: "Would you ship this PDF to your IC as-is? What's missing?"
5. **13–15 min** — Close: "Can we do 5 runs together over the next two weeks? I'll fix whatever breaks."

### Design-partner offer (keep it simple)

- Free Team tier for 8 weeks
- Weekly 20-min feedback call
- They agree to: run ≥5 real tickers, mark "shipped to IC" when used, 15-min exit interview
- You agree to: same-day bug fixes, custom report footer if needed

### Conversion to paid

After week 6, if they've shipped ≥3 theses:

> "We're moving to $[500–1500]/mo for Team. You've already got [N] decisions in the journal — want to keep the flywheel running?"

---

## 2. Demo runbook — AAPL (90 seconds)

### Pre-flight (do this before any demo)

```bash
# Backend — live mode, not stub
docker compose up -d postgres redis
export DATABASE_URL="postgresql+asyncpg://quorum:quorum@localhost:5432/quorum"
export APP_ENV="development"
unset QUORUM_LLM_STUB QUORUM_INGESTION_STUB
# Set real LLM keys in .env

alembic upgrade head
python scripts/seed_dev.py
python scripts/seed_demo_journal.py   # flywheel slide: 3 prior decisions + outcomes
# Start API + worker + frontend per README / docs/DEPLOY.md
```

**Production demo URL:** deploy latest API + worker first (includes HITL `__interrupt__` stream fix — runs pause at PM, resume in War Room). Set `DEMO_FAST_RUNS=1` on API and worker for ~2× faster live runs.

Checklist:

- [ ] `QUORUM_LLM_STUB` unset — no stub banner in demo
- [ ] Latest API + worker deployed (HITL interrupt fix on both)
- [ ] Production demos: `DEMO_FAST_RUNS=1` on API + worker (optional, ~2× faster)
- [ ] Clerk org selected in sidebar
- [ ] PostHog key set (`NEXT_PUBLIC_POSTHOG_KEY`) for metrics
- [ ] Browser zoom 100%, dark mode, sidebar collapsed on War Room run page
- [ ] Journal seeded: `python scripts/seed_demo_journal.py` (or 2–3 real prior entries)
- [ ] Report download: `R2_*` secrets set on API; **Generate report** first, then **Download** (opens signed URL in new tab)

### Recording script

| Time | Action | Say |
|------|--------|-----|
| 0:00 | Landing → War Room | "An analyst at a 12-person RIA needs a defensible AAPL thesis for tomorrow's IC." |
| 0:10 | Enter `AAPL` → Run analysis | "Quorum launches the full multi-agent workflow." |
| 0:20 | War Room streaming | "Four analysts gather evidence. Bull and bear debate. Risk committee pushes back." |
| 0:45 | PM decision card appears | "Portfolio manager decides with explicit conviction and recorded dissent." |
| 0:50 | Click a claim → provenance drawer | "Every sentence is clickable — here's the exact evidence ref." |
| 1:00 | Generate report → Download | "One-click cited report for the IC deck." (Generate first; Download opens R2 signed URL — requires `R2_*` on API) |
| 1:05 | Mark shipped → IC | "Analyst marks it shipped — we track adoption, not just generation." |
| 1:10 | Journal → calibration chart | "Every call is measured against outcomes. Hit-rate improves over time." |
| 1:20 | End | "Four minutes. Manual process: half a day. And it's auditable." |

### Fallback tickers

If AAPL is slow or rate-limited: `MSFT`, `NVDA`, `JPM` — large-cap, rich SEC/news coverage.

### If something breaks live

1. Open a **pre-recorded** completed run URL (`/war-room/{run_id}`)
2. Say: "Here's a run from this morning while the live stream reconnects"
3. Never demo with stub banner visible

---

## 3. PostHog fundraising metrics

Events are implemented in `frontend/lib/analytics.ts` and grouped by Clerk `organization`.

### Setup

1. Create a PostHog project at [posthog.com](https://posthog.com)
2. Add to `frontend/.env.local`:

```env
NEXT_PUBLIC_POSTHOG_KEY=phc_...
NEXT_PUBLIC_POSTHOG_HOST=https://us.i.posthog.com
```

3. Users are identified via Clerk; orgs use PostHog group `organization`.

### Event catalog

| Event | Metric | Key properties |
|-------|--------|----------------|
| `analysis_run_started` | Activation | `run_id`, `ticker` |
| `analysis_run_completed` | **Time-to-thesis** | `time_to_thesis_seconds`, `cost_usd`, `conviction`, `claim_count`, `mode` |
| `provenance_claim_viewed` | Trust / depth | `claim_id`, `agent`, `evidence_count` |
| `thesis_shipped_to_ic` | **% shipped to IC** | `destination` (`ic` \| `client` \| `internal`), `action`, `conviction` |
| `report_generated` | Report funnel | `run_id`, `ticker` |
| `report_downloaded` | Report funnel | `run_id`, `ticker` |
| `journal_viewed` | Flywheel engagement | `hit_rate`, `rolling_30d`, `total_outcomes`, `decision_count` |

All events include `metric_family: "fundraising"`.

### PostHog insights to create

1. **Time-to-thesis (median)** — `analysis_run_completed` → property median `time_to_thesis_seconds` (goal: < 300)
2. **Ship rate** — `thesis_shipped_to_ic` / `analysis_run_completed` per org (goal: > 40%)
3. **Provenance depth** — avg `provenance_claim_viewed` per completed run (goal: ≥ 3)
4. **Unit economics** — median `cost_usd` on `analysis_run_completed` (goal: trending down)
5. **Flywheel** — `journal_viewed` with `hit_rate` trend over time

### YC application numbers (pull monthly)

| Metric | Formula |
|--------|---------|
| Design partners | Count of orgs with ≥1 `analysis_run_completed` |
| Analyses run | Count `analysis_run_completed` |
| Ship rate | `thesis_shipped_to_ic` / `analysis_run_completed` |
| Median time-to-thesis | Median `time_to_thesis_seconds` |
| Hit rate | From Journal API / `journal_viewed.hit_rate` |

Example traction line:

> "4 boutique firms, 127 analyses, 38% shipped to IC, 4.2 min median time-to-thesis, 61% hit-rate at 1m horizon (n=34)."

---

## 4. 30-day execution calendar

| Week | Deliverable |
|------|-------------|
| 1 | Stable demo URL, record 90s video, PostHog live |
| 2 | 20 outreaches → 5 calls → 2 design partners onboarded |
| 3 | Partners run 5+ tickers each; fix top 3 bugs |
| 4 | 1 partner converts to paid; refresh metrics; draft YC app |

---

## 5. What not to do before applying

- Do not pitch "AI financial analyst platform"
- Do not demo stub mode
- Do not add API/billing features before 3 active design partners
- Do not wait for perfect hit-rate data — honest small-n beats zero
