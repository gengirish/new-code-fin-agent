# Demo Day — Live Panel Kit

Single sheet for an **MTech evaluation demo** (panel walkthrough). Optimised for reliability and for defending the *engineering contribution*, not selling. For outreach/investor framing see [`YC_GO_TO_MARKET.md`](YC_GO_TO_MARKET.md); for infra see [`DEPLOY.md`](DEPLOY.md); for the system map see [`ARCHITECTURE.md`](ARCHITECTURE.md).

**Demo target:** production — frontend `https://quorum.intelliforge.tech`, API `https://new-code-fin-api.fly.dev`. Demo against prod (already warm and monitored), keep local as backup only.

---

## 0. Pre-flight (T-30 min)

```bash
bash scripts/demo_preflight.sh          # verifies prod health + warms the frontend
```

Then do the manual checklist it prints. The two that most often kill a live demo:
- **No stub banner.** Do one real warm-up run (AAPL). If a "stub / degraded" banner shows, LLM keys are missing on API+worker or `QUORUM_LLM_STUB` is set — fix before the panel arrives.
- **Fallback tab open.** Keep a pre-recorded *completed* run URL (`/war-room/{run_id}`) in a spare tab. If the live stream stalls, switch to it and narrate — never debug live.

Optional: set `DEMO_FAST_RUNS=1` on API + worker for ~2× faster runs (one debate/risk round).

---

## 1. The one-sentence contribution (lead with this)

> Quorum is a **durable multi-agent system that produces auditable equity theses** — every claim is bound to a source span, a bull/bear/risk debate produces a conviction *corrected for evidence quality and internal disagreement*, and each decision is scored against real outcomes so past lessons feed future runs.

**What's novel vs. a generic RAG chatbot** (say this explicitly — panels probe it):

| Generic LLM/RAG app | Quorum |
|---|---|
| Answer is a black box | **Provenance:** every claim → `evidence_ids` (≥1), clickable to the source span |
| Single model, single pass | **Adversarial debate:** bull ⇄ bear + 3-way risk committee, bounded rounds |
| Confidence is vibes | **Conviction correction:** credibility scoring + contradiction detection *lower* conviction on weak/conflicting evidence |

> **Say "corrected", not "calibrated".** The mechanism demonstrably moves conviction
> (mean 0.513 → 0.285 with the trust layer on, 80-run live panel). But the Phase III
> evaluation found the layer is currently **mis-tuned**: its band thresholds are
> unreachable given the credibility scale the scorer produces, one contradiction is
> emitted unconditionally, and the system collapsed to HOLD on all 20 tickers. Claiming
> achieved calibration contradicts our own report — and a panel member who has read
> Section 4.3 will catch it. Lead with the finding instead; it is the stronger answer.
> See `docs/phase3/README.md`.
| Stateless | **Flywheel:** decision → outcome → lesson, retrieved via pgvector into the next run's PM prompt |
| Fire-and-forget HTTP call | **Durable execution:** LangGraph on a Postgres checkpointer, resumable, human-in-the-loop `interrupt()` before the PM decision |

---

## 2. Architecture whiteboard cheat-sheet (draw this if asked)

```
Browser (Next.js) ──HTTP/SSE──► FastAPI (thin routers)
                                     │  api → services → domain → repositories → infra
                                     ▼
                        enqueue Arq job (returns run_id immediately)
                                     │
                                     ▼
        Worker ── LangGraph graph (Postgres checkpointer, resumable) ──┐
                                     │                                   │
        fundamentals→sentiment→news→technical→credibility               │ Redis pub/sub
          →bull⇄bear→trader→risk(agg→cons→neu)→contradiction→PM         │      │
                                     │                                   ▼      ▼
                        writes evidence/claims/decisions            SSE → War Room (live)
                        (Postgres + pgvector, RLS on org_id)
```

Three sentences that cover 80% of the architecture questions:
1. **Why a worker, not the request?** Runs take minutes and must survive a crash — so the API only enqueues; the worker executes the graph on a **Postgres checkpointer**, and the UI watches via **Redis→SSE**.
2. **How is it multi-tenant?** Every tenant table has `org_id` with **Postgres Row-Level Security**; the session sets `app.current_org_id` once in a dependency, so no query can leak across firms (covered by `tests/test_rls.py`).
3. **Where's the "audit"?** `audit_logs` is **append-only** (never UPDATE/DELETE), and claims are immutably linked to evidence — the thesis is reconstructable and exportable.

---

## 3. Live script (~90 seconds)

| Time | Action | Say |
|------|--------|-----|
| 0:00 | War Room → enter `AAPL` → Run | "Analyst needs a defensible AAPL thesis for tomorrow's committee." |
| 0:15 | Watch the stream | "Four analysts gather evidence; bull and bear debate; a three-way risk committee pushes back — all streamed live from the worker." |
| 0:45 | PM decision card | "The portfolio manager decides with an **explicit conviction and recorded dissent** — and it paused here for human review before committing." |
| 0:55 | Click a claim → provenance drawer | "This is the point: **every sentence is clickable** back to the exact evidence span — a 10-K line, a news wire, a price series." |
| 1:05 | Generate report → Download | "One cited PDF for the committee." |
| 1:15 | Journal → calibration chart | "And every past call is scored against outcomes — hit-rate and calibration improve as the **flywheel** feeds lessons back in." |
| 1:25 | Close | "Minutes, not half a day — and fully auditable." |

Pick the ticker the panel names if they name one; otherwise `AAPL`. **Fallback tickers:** `MSFT`, `NVDA`, `JPM` (rich SEC/news coverage).

---

## 4. Anticipated panel Q&A

- **"How do you stop the LLM hallucinating a claim with no source?"** — Each node's output schema *requires* `evidence_ids` (min 1); the contradiction detector and credibility scorer run before the PM and lower conviction on weak/conflicting evidence. It can't emit an uncited claim by construction.
- **"What happens if the run crashes halfway?"** — LangGraph checkpoints to Postgres after each node; the run resumes from the last checkpoint rather than restarting. That's why it's a worker, not an HTTP handler.
- **"How is this different from just calling GPT with a big prompt?"** — See the table in §1: provenance binding, adversarial debate, calibration, durable resumable execution, and the outcome-tracking flywheel — none of which a single prompt gives you.
- **"How do you evaluate it?"** — A CI gate in `quorum/evals/` runs the full graph offline over a 20-ticker panel and fails on broken citations, skipped stages or unlabeled stub output. That protects the pipeline; it doesn't measure investment skill, which comes from the live Phase III study. There are also product metrics (time-to-thesis, cost/run, hit-rate) instrumented via PostHog. (See the evaluation section of the report.)
- **"Is it secure / multi-tenant?"** — Postgres RLS on `org_id`, Clerk org auth, scoped+hashed API keys, append-only audit log; cross-org isolation is tested.
- **"Which models / what does a run cost?"** — Cost-tier routing (`quorum/agents/llm_tiers.py`): cheap models for the four analyst nodes, mid-tier for debate, premium only for the single PM synthesis; USD metered per run.
- **"Why did conviction come out low/high here?"** — Show the trust panel: `confidence_band` + contradictions drove the PM's conviction adjustment.

- **"Is the conviction actually calibrated?"** — *No, and we measured it.* An 80-run live
  ablation on real ingested evidence shows the trust layer lowers conviction sharply
  (0.513 → 0.285) but currently **over**-corrects: the band thresholds (0.70 / 0.45) sit
  above the credibility scale the scorer actually produces (mean 0.602, max 0.652), and
  the bull-vs-bear contradiction is emitted unconditionally at ≥ medium severity via a
  `max(gap, 0.7)` floor. The system therefore returned HOLD on all 20 tickers, so accuracy
  and calibration statistics are uninformative. Both constants were chosen a priori and
  never fitted; recalibrating them against outcomes is the first Phase IV workstream.
  Answering this honestly is a stronger position than claiming a result we did not
  establish.

---

## 5. If something breaks live

1. Switch to the **pre-recorded completed run** tab: "Here's a run from this morning while the live stream reconnects."
2. Keep talking through the *provenance drawer* and *journal* — those are static and always work.
3. **Never** demo with a stub banner visible; if prod is down, the local backup (below) is the escape hatch.
4. Have `scripts/demo_preflight.sh` output from T-30 ready as proof the system was green.

---

## 6. Local backup (only if prod is unreachable)

Requires Python **3.12** (not 3.13), Docker running, and real LLM keys in `.env`:

```bash
docker compose up -d postgres redis
export DATABASE_URL="postgresql+asyncpg://quorum:quorum@localhost:5432/quorum"
export APP_ENV=development
unset QUORUM_LLM_STUB QUORUM_INGESTION_STUB      # live mode — no stub banner
alembic upgrade head
python scripts/seed_dev.py
python scripts/seed_demo_journal.py              # flywheel: prior decisions + outcomes
python scripts/smoke_live_mode.py                # asserts live LLM + real ingestion
# then start API (uvicorn quorum.main:app), worker (arq ...), and frontend (npm run dev)
```
