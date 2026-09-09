---
name: quorum-salvage
description: Port domain logic from reference projects into Quorum layered architecture without copying old structure. Use when migrating TradingAgents graph, ingestion adapters, risk math, reports, or prompts from financial-data-ingestion or TradingAgents repos.
---

# Quorum Salvage Map

**Rule:** Port logic, not structure. Target layout is in `MASTER_PROMPT.md` §2.3.

## Reference projects (on disk)

| Project | Path | Role |
|---------|------|------|
| Quorum spec | `new-code-fin-agent/MASTER_PROMPT.md` | Target architecture |
| Production fin-agent | `C:\Users\gengi\Documents\financial-data-ingestion` | Primary salvage |
| Upstream framework | `C:\Users\gengi\Documents\TradingAgents` | Graph semantics |
| SaaS infra patterns | `C:\Users\gengi\Documents\social-media-agency` | FastAPI layers, RLS, SSE, billing |
| Research UX | `C:\Users\gengi\Documents\multi-agent-deep-research` | Credibility, citations |
| Eval thesis | `literature-review-framework/.../MTech_Thesis_Proposal_FinAgentEval.md` | CI eval harness |

## File-by-file port map

| Quorum module | Salvage from |
|---------------|--------------|
| `agents/graph.py` | `financial-data-ingestion/orchestration/trading_agents_graph.py` |
| `agents/nodes/*` | `financial-data-ingestion/orchestration/agents/*` + `TradingAgents/tradingagents/agents/` |
| `agents/prompts/*` | Same agent dirs |
| `ingestion/yahoo.py` | `ingestion/yahoo_finance_api.py` |
| `ingestion/sec.py` | `ingestion/sec_filings_scraper.py` |
| `ingestion/news.py` | `ingestion/news_aggregator.py` |
| `ingestion/orchestrator.py` | `ingestion/resilient_orchestrator.py` |
| `domain/risk.py` | `models/risk_assessment.py` (VaR, Sharpe, Sortino) |
| `services/report_service.py` | `reports/agent_report_orchestrator.py`, `pdf_generator.py` |
| `services/memory_service.py` | `orchestration/memory/trading_memory.py`, `outcomes.py` |
| `infra/llm_gateway.py` | `TradingAgents/tradingagents/llm_clients/factory.py` |
| `workers/streaming.py` | `orchestration/event_bus.py` |

## What NOT to port

- Flask/hybrid server — use FastAPI only
- SQLite checkpointer — use Postgres
- JWT + Clerk + API key sprawl — unify on Clerk orgs + scoped API keys
- `create_all()` boot — Alembic only
- Local filesystem reports — R2/S3

## Gap to build fresh

- `evidence` / `claims` first-class tables + RLS
- Postgres LangGraph checkpointer
- Arq worker (not HTTP fire-and-forget)
- Decision Journal + calibration API

## Workflow

1. Read source file in reference project
2. Extract pure domain logic
3. Place in correct Quorum layer (domain/service/agent)
4. Add typed claims + evidence refs
5. Write test against golden fixture

Full integration spec: `docs/reference/TRADINGAGENTS_INTEGRATION.md`
