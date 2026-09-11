# Master Prompt — Rebuild the AI Financial Analyst as a YC-Worthy Product

> **How to use this document.** Part 1 is the strategic reframe (the *why*). Part 2 is the
> target architecture (the *what*). Part 3 is the **Master Prompt** — a single, self-contained
> block you paste into a fresh agent/session to build the whole thing from scratch. Part 4 is the
> phased build plan. You can hand Part 3 to an AI agent verbatim; Parts 1, 2, and 4 are context
> for you (and can be pasted in too).
>
> Working product name used throughout: **Quorum** (agents reach a *quorum*; every call is
> *quorate* — backed by evidence and a vote). Replace freely.

---

## Part 1 — The Strategic Reframe (making it fundable)

### 1.1 The problem with the current framing
"An AI-powered financial analysis platform" describes a *category*, not a *company*. It has no
sharp customer, no wedge, and no reason it wins. To be YC-worthy the same technology must be
pointed at **one painful, specific job** for **one specific buyer**.

### 1.2 The wedge (pick a beachhead, not "everyone")
**Beachhead ICP:** boutique investment firms — independent RIAs, small hedge funds, family
offices, and equity-research shops (2–50 people). They have real money and real regulatory
pressure but *no* dedicated research-engineering team.

**The job to be done:** "Give me a defensible, documented investment thesis on a name — fast —
that I can put in front of a client or an IC (investment committee) and stand behind in an audit."

Today they do this with analysts + spreadsheets + a pile of PDFs, and they can't show their work
at scale. That's the wedge.

### 1.3 The one-liner
> **Quorum is an AI research team that produces defensible, auditable investment theses — it
> shows its evidence, debates itself, remembers every call, and proves whether it was right.**

### 1.4 Why this is defensible (the moat = a data flywheel)
Your existing code already contains the crown jewels; make them the *product*, not a side effect:

1. **Provenance-first output.** Every claim links to a source span (a line in a 10-K, a news
   sentence, a price series). "Show your work" is a compliance feature *and* a trust feature.
2. **Adversarial debate.** Bull vs. bear vs. risk committee is not a gimmick — it's how you get
   *calibrated* conviction instead of confident hallucination.
3. **Decision → outcome memory (the flywheel).** Every recommendation is tracked against what
   actually happened. Over time you accumulate a proprietary, per-firm dataset of
   `thesis → debate → decision → outcome → lesson`. This is the compounding moat: it is *not*
   in any base model, competitors can't scrape it, and it makes the product measurably better for
   *that customer* every week.
4. **Auditability.** Immutable run logs + evidence graph = the thing regulators and ICs need and
   generic chatbots can never provide.

**Why now:** models finally reason well enough to debate; structured-output + tool-use is
reliable; and RIAs are under rising SEC pressure to document their process. Generic AI chat is
banned or distrusted in these firms *precisely because it can't cite or be audited*.

### 1.5 Business model
- **Seat + usage SaaS.** Solo ($/mo, capped analyses), Team (seats + shared workspace, SSO-lite),
  Enterprise (SSO/SCIM, audit export, data residency, custom agents).
- **Usage meter:** per *analysis run* and per *API call* (research-as-an-API is the expansion
  motion). Bill via Stripe, usage-based.
- **Expansion:** the memory/outcome dataset creates lock-in; the API creates embedded revenue.

### 1.6 What to explicitly NOT do (scope discipline)
- Not a robo-advisor. Not executing trades for retail (regulatory quicksand). Paper/broker
  execution stays optional and behind a clear "not investment advice" boundary.
- Not "chat with your portfolio." The product is *structured, auditable research artifacts*, not a
  chatbot.

### 1.7 The three metrics that make it fundable
1. **Time-to-thesis** (target: < 5 min for a documented, cited thesis vs. hours manually).
2. **Calibration / hit-rate** of recommendations vs. outcomes over time (the flywheel proof).
3. **Analyst adoption** = % of theses the firm actually ships to clients/IC (retention proxy).

---

## Part 2 — Target Architecture (what "good" looks like)

### 2.1 Principles
- **Domain-driven, not one god-file.** Clear layers: `api (routers) → services → domain →
  repositories → infra`. No business logic in route handlers.
- **Async + typed end to end.** FastAPI + Pydantic v2 + SQLAlchemy 2.0 typed. (The current file is
  *named* FastAPI but is Flask — actually be FastAPI this time.)
- **One source of schema truth.** Alembic-only. No `create_all()` at boot. Postgres-only
  (drop SQLite except as an explicit test fixture).
- **Durable agent runs.** Long multi-agent workflows must survive restarts: LangGraph with a
  **Postgres checkpointer**, executed by a real task worker (Arq/Celery/Temporal) — not
  fire-and-forget HTTP dispatch.
- **Provenance is a first-class table**, not a log line.
- **Evals in CI.** Agent output quality and backtested decision accuracy are tested like code.
- **Hard tenant isolation.** Postgres Row-Level Security keyed by `org_id`, not hopeful `WHERE`
  clauses. Reports live in object storage (R2/S3), scoped per org, never the local filesystem.

### 2.2 Reference stack (greenfield)
| Layer | Choice | Why |
|---|---|---|
| API | **FastAPI** (Python 3.12), Pydantic v2 | async, typed, auto OpenAPI, matches AI ecosystem |
| ORM / migrations | SQLAlchemy 2.0 (typed) + **Alembic only** | single schema source of truth |
| DB | **Neon Postgres + pgvector** | serverless PG + evidence embeddings in one place |
| Cache / queue / pubsub | **Upstash Redis** (or Redis) | rate limits, SSE fan-out, job queue backbone |
| Agent orchestration | **LangGraph + Postgres checkpointer** | durable, resumable, human-in-the-loop |
| Task workers | **Arq** (async) or Celery / Temporal (if you need workflow durability guarantees) | real background execution, retries |
| LLM access | **Gateway** (Vercel AI Gateway / LiteLLM / OpenRouter) + structured outputs | multi-provider, failover, cost tracking, prompt versioning |
| Vector / retrieval | pgvector (start) → dedicated store only if needed | keep infra small |
| Object storage | **Cloudflare R2 / S3** | reports, filings, artifacts |
| Auth (B2B) | **Clerk (orgs)** or **WorkOS** (SSO/SCIM) + API keys for programmatic | drop the 3-way JWT/Clerk/APIkey sprawl |
| Observability | **Langfuse** (agent traces; self-hostable) + **OpenTelemetry** + **Sentry** + cost meter | prove quality, debug, bill |
| Frontend | **Next.js 15 (App Router)** + Tailwind + shadcn/ui + TanStack Query | marketing site + app + streaming UI in one |
| Payments | **Stripe** (seats + usage metering) | billing |
| Product analytics | **PostHog** | funnel, retention, activation |
| GPU (optional) | **Modal** (scale-to-zero) for TimeGAN / local LLM | keep API box thin |
| Deploy | Frontend → **Vercel**; API + workers → **Fly.io/Railway**; DB → **Neon**; Redis → **Upstash** | |

### 2.3 Target module layout (backend)
```
quorum/
├── api/                      # FastAPI routers ONLY (thin) — one file per domain
│   ├── deps.py               # auth, db session, current org (RLS context)
│   ├── v1/{auth,analysis,portfolio,watchlists,reports,admin,keys}.py
│   └── internal/{worker,health}.py
├── services/                 # use-cases / business logic (no HTTP, no SQL details)
│   ├── analysis_service.py   # create run, dispatch, stream, fetch
│   ├── evidence_service.py   # provenance graph, citations
│   ├── memory_service.py     # decision→outcome flywheel
│   └── report_service.py
├── domain/                   # pure models, enums, value objects, agent contracts
├── repositories/             # SQLAlchemy data access, one per aggregate
├── agents/                   # LangGraph graph + nodes (analysts, debate, risk, PM)
│   ├── graph.py              # the StateGraph wiring
│   ├── nodes/                # one file per agent
│   ├── state.py              # typed AgentState
│   └── prompts/              # versioned prompt templates
├── ingestion/                # yahoo, sec, news, social — each behind a Source interface
├── infra/                    # db, redis, storage, llm_gateway, queue, telemetry
├── workers/                  # arq/celery tasks that RUN the graph durably
├── evals/                    # eval harness + golden datasets (runs in CI)
├── alembic/                  # migrations (the ONLY schema authority)
└── main.py                   # app factory
```

### 2.4 The core data model additions (what makes it Quorum, not a demo)
Beyond the existing tables, make these **first-class**:
- `evidence` (id, org_id, run_id, source_type, source_ref, span, content, embedding vector,
  retrieved_at) — every claim cites one or more of these.
- `claims` (id, run_id, agent, text, stance, confidence) ↔ `claim_evidence` (join).
- `decisions` (id, run_id, ticker, action, conviction, thesis_summary, decided_at).
- `outcomes` (id, decision_id, horizon, realized_return, benchmark_return, was_correct,
  measured_at) — populated by a scheduled job. **This closes the flywheel.**
- `lessons` (id, org_id, decision_id, embedding, text) — reflection output fed back into future
  prompts via retrieval.
- All tables carry `org_id` and are protected by **RLS**.

### 2.5 The agent workflow (keep the good, harden it)
Keep the TradingAgents topology (fundamentals/sentiment/news/technical analysts → bull/bear
debate → trader → aggressive/conservative/neutral risk debate → portfolio manager), but:
- Every node must **emit typed claims with evidence refs** (no free-text-only outputs).
- Debate rounds are **bounded and logged** as `debate_transcripts` (already modeled).
- The PM node produces a `decision` row + a conviction score + explicit dissent summary.
- Runs are **checkpointed to Postgres** and **resumable**; human-in-the-loop is a first-class
  interrupt, not a bolt-on.
- Emit progress over a **Redis stream** → SSE/WebSocket to the UI (streaming reasoning is the
  "wow" moment in the demo).

### 2.6 Usability upgrades (the product surface)
1. **Streaming "war room" view.** Watch analysts post claims, bull/bear debate live, risk
   committee push back, PM decide — with a running confidence meter.
2. **Trust/Provenance panel.** Click any sentence in the thesis → highlight the exact source span.
3. **Decision Journal.** Every past call, its thesis, and its *outcome* (green/red), with the
   firm's rolling hit-rate and calibration chart. This is the retention hook.
4. **One-click auditable report.** Cited HTML/PDF, stored in object storage, shareable link with
   expiry, watermarked "not investment advice."
5. **Watchlist autopilot.** Nightly re-runs; alerts when a thesis materially changes ("bear case
   just strengthened on AAPL").
6. **Research-as-an-API.** The same run available via a clean, documented REST/OpenAPI surface +
   API keys — the embedded-revenue expansion path.
7. **Degraded-mode honesty.** When LLM keys/GPU are absent, the UI clearly says "demo/stub mode" —
   never silently serve fake conviction.

### 2.7 Security & compliance (table stakes for finance)
- RLS-based tenant isolation; no unauthenticated admin/setup endpoints.
- Immutable audit log (append-only) for every decision and admin action.
- Standardized auth (Clerk/WorkOS), short-lived tokens, API-key scoping.
- Secrets only via env/secret manager; no defaults in code.
- Clear "not investment advice" disclaimers; SOC2 roadmap; data-deletion/export endpoints.

---

## Part 3 — THE MASTER PROMPT (paste this into a fresh build agent)

> Paste everything in this fenced block. It is self-contained.

```
You are the founding engineer building "Quorum", a YC-worthy SaaS. Build it from scratch in this
empty (or to-be-replaced) repository. Do not assume any existing code; design cleanly.

## PRODUCT
Quorum is an AI research team for boutique investment firms (independent RIAs, small hedge funds,
family offices, equity-research shops, 2–50 people). It produces DEFENSIBLE, AUDITABLE investment
theses on public equities. Its differentiators, which must be first-class in the architecture:
  1. PROVENANCE — every claim links to an exact source span (10-K line, news sentence, price series).
  2. ADVERSARIAL DEBATE — bull vs bear vs a risk committee produce calibrated conviction.
  3. DECISION→OUTCOME MEMORY (the moat/flywheel) — every recommendation is tracked against what
     actually happened; reflections feed future runs and improve per-firm accuracy over time.
  4. AUDITABILITY — immutable, exportable run logs + an evidence graph.
Business model: seat + usage SaaS (Stripe), with a research-as-an-API expansion path.
Explicitly NOT: a retail robo-advisor, a trade executor, or a generic "chat with your portfolio" bot.

## NON-NEGOTIABLE ARCHITECTURE RULES
- Language/stack: Python 3.12, FastAPI (ACTUALLY FastAPI — async, typed), Pydantic v2,
  SQLAlchemy 2.0 (typed), Alembic. Postgres (Neon) + pgvector. Redis (Upstash) for cache, rate
  limiting, SSE fan-out, and the job-queue backbone. Frontend: Next.js 15 App Router + TypeScript
  + Tailwind + shadcn/ui + TanStack Query.
- Layering (strict): api routers (thin) → services (use-cases) → domain (pure models) →
  repositories (SQLAlchemy) → infra. NO business logic in route handlers. NO SQL in services.
- Schema: Alembic migrations are the ONLY source of truth. Never call create_all() at runtime.
  Never ship an unauthenticated setup/seed endpoint.
- Tenant isolation: Postgres Row-Level Security keyed by org_id on every tenant table. Reports and
  artifacts go to object storage (R2/S3) scoped per org — never the local filesystem.
- Agent orchestration: LangGraph with a POSTGRES CHECKPOINTER so runs are durable and resumable.
  Runs execute in a background WORKER (Arq or Celery), never fire-and-forget inside a request.
  Human-in-the-loop is a first-class LangGraph interrupt.
- Every agent node must output TYPED CLAIMS with evidence references — never free text only.
- LLM access goes through a single gateway/adapter with multi-provider failover, structured
  outputs, prompt versioning, and per-run cost + token accounting. When no keys are present, run a
  clearly-labeled deterministic STUB mode; NEVER present stub output as real conviction.
- Observability: Langfuse traces for every agent run, OpenTelemetry + Sentry, and a cost meter.
- Tests + EVALS run in CI: unit + integration + an eval harness with golden datasets that scores
  agent output quality AND backtested decision accuracy. A regression in eval score fails CI.
- Auth: one B2B provider (Clerk orgs or WorkOS SSO/SCIM) + scoped API keys. No JWT/Clerk/API-key
  sprawl.

## DATA MODEL (first-class tables; all tenant tables carry org_id + RLS)
- Core: organizations, users, memberships/roles (RBAC: admin/manager/analyst/viewer), api_keys,
  audit_logs (append-only).
- Market: tickers, price_series, sec_filings, news_articles, social_posts, ingestion_runs.
- Research run: analysis_runs, agent_steps, debate_transcripts.
- Provenance: evidence(source_type, source_ref, span, content, embedding), claims(agent, text,
  stance, confidence), claim_evidence (join).
- Flywheel: decisions(ticker, action, conviction, thesis_summary), outcomes(decision_id, horizon,
  realized_return, benchmark_return, was_correct), lessons(embedding, text).
- Product: watchlists, watchlist_items, reports(storage_url, expires_at), subscriptions/usage.

## AGENT WORKFLOW (LangGraph StateGraph, durable)
fundamentals + sentiment + news + technical analysts (each emits claims+evidence) →
bull_researcher ⇄ bear_researcher (bounded debate, logged) → trader (draft decision) →
risk committee: aggressive ⇄ conservative ⇄ neutral (bounded debate) → portfolio_manager
(final decision row + conviction + explicit dissent summary) → END.
Stream progress to a Redis stream; expose via SSE (/runs/{id}/stream) and WebSocket. Persist a
checkpoint after every node. Before finalizing, retrieve relevant past `lessons` (pgvector) and
inject them into the PM prompt.

## INGESTION
Each source (Yahoo Finance, SEC EDGAR, financial news, Reddit/StockTwits) implements a common
`Source` interface with retry/backoff, caching (Redis), and rate-limit handling. A resilient
orchestrator fetches in parallel, validates, persists to Postgres, and writes evidence rows with
source spans. Nightly scheduled job (worker) refreshes watchlists and re-runs theses.

## PRODUCT SURFACE (frontend, Next.js)
- Marketing/landing (SSR, SEO, llms.txt) + authed app.
- "War Room": live streaming view of analysts posting claims, bull/bear debate, risk pushback, PM
  decision, with a live confidence meter.
- Trust/Provenance panel: click any thesis sentence → highlight exact source span.
- Decision Journal: every past call + its outcome (green/red), rolling firm hit-rate + calibration
  chart. This is the retention hook — build it early.
- One-click auditable report (cited HTML/PDF in object storage, expiring share link,
  "not investment advice" watermark).
- Watchlist autopilot with "thesis changed" alerts (email/Slack).
- Settings: org, members/RBAC, API keys, billing (Stripe), usage.
- Honest degraded-mode banner when running without live LLM/GPU.

## OUTCOME/FLYWHEEL JOB
A scheduled worker measures realized vs benchmark return for each decision at defined horizons
(e.g. 1w/1m/3m), writes `outcomes`, marks was_correct, and runs a reflection step that writes a
`lesson` (embedded) per decision. Surface rolling calibration in the Decision Journal and use it
in fundraising metrics.

## SECURITY & COMPLIANCE
RLS tenant isolation; append-only audit log; no default secrets in code; scoped API keys;
short-lived tokens; "not investment advice" disclaimers everywhere; data export + deletion
endpoints; SOC2-readiness notes in docs.

## DELIVERABLES & QUALITY BAR
- Clean modular repo per the layout above; typed throughout; no god-files (>~400 lines is a smell).
- Alembic migrations, seed script (idempotent, authed/CLI only), .env.example, README with a
  10-minute local quickstart using docker-compose (Postgres + Redis).
- pytest suite (unit + integration) + eval harness, all green in CI (GitHub Actions).
- OpenAPI docs auto-generated; a documented public API + API-key auth.
- Dockerfiles for api and worker; deploy config for Vercel (frontend) + Fly/Railway (api+worker) +
  Neon + Upstash. Health checks. Zero unauthenticated privileged endpoints.

## HOW TO PROCEED
Work in the phases below. After each phase: run tests + evals, commit, and summarize what changed
and what's next. Ask me only when a decision materially changes scope, cost, or the regulatory
surface; otherwise pick sensible defaults and note them.

PHASE 0: Repo skeleton, docker-compose (PG+Redis), config, app factory, health, CI pipeline.
PHASE 1: Data model + Alembic + RLS + auth (org/RBAC/API keys) + tenant plumbing.
PHASE 2: Ingestion sources behind the Source interface + evidence rows with provenance.
PHASE 3: LangGraph agent graph (durable, Postgres checkpointer) emitting typed claims+evidence,
         run via worker, streaming over Redis→SSE.
PHASE 4: Decisions + outcomes + lessons flywheel job + Decision Journal API.
PHASE 5: Reports (cited, object storage) + watchlist autopilot + alerts.
PHASE 6: Next.js frontend (War Room, Trust panel, Decision Journal, billing).
PHASE 7: Eval harness in CI (agent quality + backtested accuracy), observability, cost metering.
PHASE 8: Deploy configs, docs, "not investment advice"/compliance surface, load test.

Begin with Phase 0. Show me the proposed file tree and the docker-compose + config before writing
the bulk of the code.
```

---

## Part 4 — Phased Build Plan (for you, the operator)

| Phase | Goal | "Done" looks like |
|---|---|---|
| 0 | Skeleton + infra | `docker compose up` gives PG+Redis+API; `/health` green; CI runs |
| 1 | Tenancy + auth | RLS enforced; can't read another org's rows even with a raw query |
| 2 | Ingestion + provenance | Every ingested fact produces an `evidence` row with a source span |
| 3 | Durable agents | Kill the worker mid-run; it resumes from checkpoint; UI streams reasoning |
| 4 | Flywheel | A month-old decision shows a real `outcome`; Decision Journal shows hit-rate |
| 5 | Reports + autopilot | Cited PDF in R2; nightly re-run fires a "thesis changed" alert |
| 6 | Product UI | War Room + Trust panel demo-ready; Stripe billing live |
| 7 | Evals + obs | Eval score gates CI; Langfuse trace + cost per run visible |
| 8 | Ship | One-command deploy; compliance surface; load-tested |

### Fundraising proof-points to instrument from day one
- **Time-to-thesis** (activation).
- **Rolling calibration / hit-rate** (the flywheel working — this is the slide).
- **% theses shipped to clients/IC** (retention).
- **Cost per analysis** trending down as caching/lessons kick in (unit economics).

### Migration note (reusing today's code)
You are rebuilding, but salvage the *logic*, not the *structure*: the TradingAgents graph topology,
the ingestion source adapters, the risk math (VaR/Sharpe/Sortino), the report templates, and the
agent prompts are all reusable — port them into the new layered modules with typed claims +
evidence, rather than starting the domain logic from zero.
```
