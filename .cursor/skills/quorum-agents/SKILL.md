---
name: quorum-agents
description: LangGraph multi-agent research workflow for Quorum — TradingAgents topology with typed claims, evidence, debate transcripts, Postgres checkpointing, and worker execution. Use when building or modifying agent nodes, graph wiring, prompts, or streaming run progress.
---

# Quorum Agent Engine

## Graph wiring

Reference topology from `TradingAgents` + `financial-data-ingestion/orchestration/trading_agents_graph.py`.

```
StateGraph(AgentState)
  → fundamentals_analyst, sentiment_analyst, news_analyst, technical_analyst
  → bull_researcher ⇄ bear_researcher (max_rounds=config)
  → trader
  → risk_aggressive ⇄ risk_conservative ⇄ risk_neutral
  → portfolio_manager
```

## AgentState (typed)

```python
class AgentState(TypedDict):
    run_id: str
    org_id: str
    ticker: str
    claims: Annotated[list[Claim], add_claims]
    evidence: list[Evidence]
    debate_transcripts: list[DebateRound]
    draft_decision: DecisionDraft | None
    final_decision: Decision | None
    lessons_context: list[str]
```

## Node contract

Each analyst node:
1. Pulls ingested data via service (not direct HTTP)
2. Calls LLM gateway with structured output schema
3. Persists `claims` + links `claim_evidence`
4. Emits Redis stream event for War Room UI

## Checkpoint + worker

```python
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

checkpointer = AsyncPostgresSaver(conn)
graph = builder.compile(checkpointer=checkpointer, interrupt_before=["portfolio_manager"])
```

Arq task `run_analysis(run_id)` — never inside FastAPI route beyond enqueue.

## Prompt versioning

Store under `agents/prompts/v{semver}/`. Log prompt version on `analysis_runs`.

## Salvage sources

| Component | Reference path |
|-----------|----------------|
| Graph topology | `C:\Users\gengi\Documents\TradingAgents\tradingagents\graph\` |
| Production graph | `financial-data-ingestion/orchestration/trading_agents_graph.py` |
| Agent prompts | `financial-data-ingestion/orchestration/agents/` |
| Structured output | `orchestration/agents/schemas.py`, `utils/structured.py` |
| Stub mode | `DeterministicStubChatModel` in trading_agents_graph.py |
| Memory/reflection | `orchestration/memory/`, `TradingAgents/graph/reflection.py` |

## Integration spec

Full multi-agent spec: `docs/reference/TRADINGAGENTS_INTEGRATION.md`
