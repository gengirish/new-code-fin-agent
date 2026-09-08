# Phase III demo runbook

A demo of Quorum for the project guide, run against production
(`https://quorum.intelliforge.tech`). Roughly **12 minutes** of live driving,
sitting after slide 15 of `Phase3_Presentation.pdf`.

The repository already carries the automation this runbook drives —
`scripts/demo_preflight.sh` and `scripts/demo_live_run.sh`. This document adds
the timing, the narration, and the decision points, so the demo is a rehearsed
sequence rather than an improvisation in front of an audience.

**The single rule:** a full analysis takes ~200 seconds. Never stand in silence
waiting for it. Start the live run *first*, then talk over it.

---

## T-30 min — pre-flight

```bash
bash scripts/demo_preflight.sh
```

This checks API health, that `db` and `redis` are up, that the reported mode is
`live` and not `stub`, and warms both the frontend and the API so the first
click in the room is not a cold start. Neon autosuspends an idle database; the
warm-up matters.

Then do the manual half of the checklist the script prints. Two items on it are
the ones that actually bite:

- **No stub banner.** If the API reports `"mode":"stub"`, the LLM keys are
  missing on the Fly machine and every number in the demo would be fabricated.
  The report makes "never present stub output as real" a design principle —
  demoing in stub mode would violate it in front of the person assessing it.
  Fix the secret and redeploy, or fall back to the recorded run (below).
- **Warm-up run completed end to end**, including the resume at the interrupt.
  This confirms the worker is consuming from Redis with the *write* token.

Also, before you start:

- Browser at 100% zoom, sidebar collapsed on the run page, notifications off.
- A **fallback tab** open on a completed run: `/war-room/<known-good-run-id>`.
  Have this even if pre-flight is green.
- Slides on the projector, browser on a second window you can alt-tab to — do
  not present from inside the browser.

---

## T-0 — the demo

### Step 1 (0:00–0:45) — Start the run before you explain anything

Open `/war-room`, enter a ticker, start the analysis.

> "This is going to take about three minutes, so I'll start it now and talk
> through what's happening while it runs."

Pick a ticker from the evaluated panel so the evidence corpus is already
ingested and the run is representative of the reported numbers.

### Step 2 (0:45–3:30) — Narrate the stream while it runs

The War Room consumes server-sent events from `/api/v1/runs/{id}/stream`. Agents
light up in the fixed order from slide 5.

Talking points, in the order the stages will actually fire:

- **Four analysts** — fundamentals, sentiment, news, technical. Each emits typed
  claims, and each claim carries at least one evidence reference. Point at the
  claim counter climbing.
- **Credibility scorer** — this is the trust layer. Say out loud that this is
  the component the results section shows to be mis-tuned; getting ahead of it
  is much stronger than being asked about it later.
- **Bull vs bear** — bounded at two rounds. Bounded, not open-ended, because an
  unbounded debate has no cost ceiling and no termination guarantee.
- **Trader, then the three risk voices** — aggressive, conservative, neutral.
- **Contradiction detector** — cross-source conflicts.

If the guide interrupts with a question here, take it. The run continues without
you.

### Step 3 (3:30–5:00) — The interrupt: the human gate

The graph is compiled with `interrupt_before=["portfolio_manager"]`. The run
stops and waits.

> "It has not made a recommendation yet. It cannot — the graph is compiled to
> stop before the portfolio manager and wait for a human. The decision row is
> only written after someone approves. That is the difference between a system
> that advises and one that acts."

Resume it in the UI. Let the PM node finish.

### Step 4 (5:00–7:30) — Provenance: the core claim of the project

This is the part the whole project exists for. Do not rush it.

1. Open the thesis. Pick any sentence.
2. Click the claim. The provenance drawer opens on the exact evidence span.
3. Show the source: the filing item, the article, the post — and the retrieval
   timestamp.

> "Every claim in this thesis is bound to a span like this one. Not because the
> model was asked to cite its sources — because a claim with no evidence
> reference is not a structure the schema can build. Over 865 claims in the
> evaluation, that held 100% of the time, in every ablation arm."

If the guide asks "what if the model just cites something irrelevant?" — that is
the right question and the report already concedes it. The measurement is that
a span exists and is retrievable, **not** that the span entails the claim.
Entailment checking is Phase IV. Say so plainly; do not defend past the evidence.

### Step 5 (7:30–9:00) — Conviction, and the negative result

Show the conviction figure and the confidence band on the completed run.

> "This is where the honest part of the report is. The band is low, conviction
> is suppressed, and the recommendation is HOLD. It was HOLD on all twenty
> tickers in the evaluation. The cause is two constants — thresholds that the
> credibility scale can never reach, and a contradiction that fires
> unconditionally whenever a debate happened at all."

Then flip to slide 12 if the guide wants the diagnosis in detail. Having the
failure diagnosed to a named line of code is a much better position than having
a result you cannot explain.

### Step 6 (9:00–10:30) — Audit trail and export

- Open the append-only audit log: decision finalised, report shared, export.
- Generate the PDF, show the "Not investment advice" footer.
- Point out that the log is append-only by policy — no UPDATE, no DELETE.

### Step 7 (10:30–12:00) — Tenant isolation

Two organisations, the same query, different rows.

> "This is Postgres Row-Level Security, not an application `WHERE` clause. The
> isolation test in the report runs an identical unqualified query under two
> database roles: the non-superuser sees one row out of twenty-three."

If a second org is not set up in the demo tenant, show the isolation table on
slide 13 instead and say the test is in `tests/test_rls.py` — do not improvise
a live cross-tenant query you have not rehearsed.

---

## Fallbacks

Decide these *before* you are standing up.

| If | Then |
| --- | --- |
| Run stalls past ~4 min | Switch to the fallback tab with the completed run. Say "this one I ran earlier" — do not pretend it is live. |
| API health fails at pre-flight | Run the demo locally (below). Say the deployment is down; the system is the same. |
| `"mode":"stub"` and cannot be fixed | **Do not demo the analysis.** Walk the recorded run and the evidence artifacts. Stub output presented as real is the one thing the report says never to do. |
| Venue network fails | Local demo, or slides plus the recorded run screenshots. |
| Guide asks for a number you do not remember | `docs/phase3/evidence/summary.json` is the source of truth. Open it. |

### Local fallback

```bash
docker compose up -d postgres redis
alembic upgrade head
python scripts/seed_dev.py
uvicorn quorum.main:app --reload           # terminal 1
arq quorum.workers.settings.WorkerSettings # terminal 2
cd frontend && npm run dev                 # terminal 3
```

Do not set `QUORUM_LLM_STUB` or `QUORUM_INGESTION_STUB` for a demo. Without live
LLM keys the run is labelled `stub`, and a stub run demonstrates the pipeline's
contracts, not the system's behaviour.

### Headless verification

If you want to prove the journey works without driving the UI — useful the night
before, or if the projector fails:

```bash
QUORUM_TOKEN='eyJ...' bash scripts/demo_live_run.sh AAPL
```

It creates a run, waits for the interrupt, resumes, and prints the final state
plus a claims-versus-evidence count. Clerk tokens expire in about 60 seconds, so
mint one immediately before running it.

---

## Questions the guide is likely to ask

**"Why is everything HOLD? Is the system just broken?"**
It is mis-tuned, and the cause is localised. The trust layer applies its
harshest adjustment on every run and tells the portfolio manager its evidence is
weak, so the model declines to take a position — which is the correct behaviour
given the input it is handed. Removing the trust layer raises mean conviction
from 0.285 to 0.513 and produces BUY calls, which is what isolates the cause to
that layer rather than to the model or the evidence.

**"So what did you actually establish?"**
That provenance can be enforced structurally rather than requested — 100% of
865 claims, with no escape route through malformed output or retries. That
execution survives a process kill with no replayed work. That tenant isolation
holds at the database. And that it costs about six cents and 200 seconds per
audited thesis.

**"Why not compare returns against TradingAgents or FinAgent?"**
Because they report over their own universes, horizons and cost models, and a
return comparison across different panels measures the panels. The report says
this explicitly rather than manufacturing a favourable benchmark — and with a
constant recommendation there is nothing to compare anyway.

**"Is the evidence real or synthetic?"**
Real, and the run record proves it: every run is tagged with whether the LLMs
were live and whether evidence was ingested or synthesised, and those tags are
printed into the report's configuration table. The evaluated run is
`llm_mode: live`, `evidence_source: ingested`, `price_source: historical`.
An earlier synthetic-evidence run is kept in
`docs/phase3/archive_synthetic_evidence_run/` for comparison; swapping in the
real corpus changed neither the action distribution nor the conviction range,
which is how the report rules out evidence quality as the cause of the collapse.

**"What is the first thing you fix?"**
Refit the band thresholds to the credibility scale the scorer actually occupies,
and remove the 0.7 severity floor on the bull/bear contradiction. Then re-run
the panel. Every accuracy claim is blocked behind those two changes.

---

## After the demo

Keep the run id you demoed. It is a real, complete, audited run, and it makes a
good fallback tab for the next demo.
