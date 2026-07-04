# Reference Projects Study

Study of repos under `C:\Users\gengi\Documents` relevant to building **Quorum**.

## Tier 1 — Direct lineage

### `financial-data-ingestion` ⭐ Primary implementation

**Path:** `C:\Users\gengi\Documents\financial-data-ingestion`

Production "AI Financial Analyst" — multi-source ingestion, TradingAgents LangGraph pipeline, React/Vite dashboard, Fly.io + Vercel.

**Salvage:**
- `orchestration/trading_agents_graph.py` — agent graph
- `orchestration/agents/*` — analyst nodes + prompts
- `ingestion/*` — Yahoo, SEC, news, social adapters
- `ingestion/resilient_orchestrator.py` — retry/backoff
- `orchestration/memory/*` — decision memory, outcomes
- `models/risk_assessment.py` — VaR, Sharpe, Sortino
- `reports/*` — HTML/PDF report generation
- `orchestration/event_bus.py` — SSE streaming

**Cursor assets:** `.cursor/skills/` (5 domain skills + `TRADINGAGENTS_INTEGRATION.md`)

**Gaps vs Quorum:** Flask hybrid (not layered FastAPI), no RLS, auth sprawl, SQLite checkpointer, evidence not first-class tables.

---

### `TradingAgents` — Upstream framework

**Path:** `C:\Users\gengi\Documents\TradingAgents`

TauricResearch multi-agent trading simulation (AAAI 2025). CLI-first LangGraph.

**Salvage:**
- `tradingagents/graph/trading_graph.py` — canonical topology
- `tradingagents/agents/*` — role definitions + prompts
- `tradingagents/llm_clients/factory.py` — multi-provider LLM
- `graph/reflection.py`, `graph/checkpointer.py` — memory patterns

---

### `new-code-fin-agent` — This repo (Quorum greenfield)

**Path:** `C:\Users\gengi\Documents\new-code-fin-agent`

Contains `MASTER_PROMPT.md` — target product spec and 8-phase plan. Agent tooling in `.cursor/`.

---

## Tier 2 — Architectural references

### `social-media-agency` (CampaignForge)

**Path:** `C:\Users\gengi\Documents\social-media-agency`

Best **FastAPI + LangGraph + Next.js + Neon + Clerk + Stripe** reference in Documents.

**Salvage:**
- Layered backend: routers → services → models
- `langgraph-checkpoint-postgres`
- Multi-tenant queries + Redis caching
- SSE/WebSocket realtime
- Stripe billing patterns

**Cursor assets:** `.cursor/skills/agency-*`, `.cursor/rules/deployment-domains.mdc`

---

### `multi-agent-deep-research` (Chronicle)

**Path:** `C:\Users\gengi\Documents\multi-agent-deep-research`

Multi-agent research with cited reports, credibility scoring, contradiction detection.

**Salvage:** Trust/provenance UX, cited report assembly, progress streaming — maps to War Room + Trust panel.

---

### `intensive-bootcamp/W1_Day-02`

**Path:** `C:\Users\gengi\Documents\intensive-bootcamp\W1_Day-02`

LangGraph + FastAPI + BullMQ + Upstash Redis + Neon.

**Salvage:** Worker + queue + durable run pattern.

---

### `Desktop/fpna-insights-pro`

**Path:** `C:\Users\gengi\Documents\Desktop\fpna-insights-pro`

FP&A dashboard — FastAPI + Next.js 16 monorepo.

**Salvage:** App factory, JWT auth middleware, dashboard KPI layout.

**Cursor assets:** `.cursor/skills/fpna-*`

---

## Tier 3 — Research / eval

### `literature-review-framework`

FinAgentEval thesis proposal, FinanceBench benchmark — use for Phase 7 eval harness design.

---

## Salvage priority matrix

| Quorum need | Best source |
|-------------|-------------|
| Agent topology + prompts | `financial-data-ingestion` + `TradingAgents` |
| Ingestion adapters | `financial-data-ingestion/ingestion/` |
| FastAPI layering + RLS | `social-media-agency` |
| Postgres checkpointer | `social-media-agency` |
| SSE War Room | `financial-data-ingestion` event bus + `social-media-agency` realtime |
| Decision flywheel | `financial-data-ingestion/orchestration/memory/` |
| Eval harness | FinAgentEval proposal + FinanceBench |
| Next.js app shell | `fpna-insights-pro`, `social-media-agency` frontend |

## Recommended reading order

1. `MASTER_PROMPT.md`
2. `financial-data-ingestion` README + `orchestration/trading_agents_graph.py`
3. `docs/reference/TRADINGAGENTS_INTEGRATION.md`
4. `social-media-agency` backend structure
5. FinAgentEval proposal (eval strategy)
