# 🚀 TradingAgents Integration — Cursor Multi-Agent Implementation Spec

> **Project:** Financial AI System (MTech Project)  
> **Baseline Repo:** [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents)  
> **Goal:** Fundamentally re-architect the Financial AI System around TradingAgents' multi-agent LLM framework, while preserving and amplifying our unique production-grade capabilities.  
> **Execution Mode:** Cursor Multi-Agent — agents should work in parallel where dependencies allow.

---

## 📋 Table of Contents

1. [Strategic Overview](#1-strategic-overview)
2. [Architecture Blueprint](#2-architecture-blueprint)
3. [Agent Task Assignments](#3-agent-task-assignments)
4. [Phase 1 — Foundation Setup](#phase-1--foundation-setup)
5. [Phase 2 — Core Agent Architecture](#phase-2--core-agent-architecture)
6. [Phase 3 — Data Adapter Layer](#phase-3--data-adapter-layer)
7. [Phase 4 — Persistence & State Layer](#phase-4--persistence--state-layer)
8. [Phase 5 — Frontend & Reports Integration](#phase-5--frontend--reports-integration)
9. [Phase 6 — Multi-LLM Config & Deployment](#phase-6--multi-llm-config--deployment)
10. [File-by-File Change Map](#file-by-file-change-map)
11. [Testing Strategy](#testing-strategy)
12. [Constraints & Rules](#constraints--rules)

---

## 1. Strategic Overview

### What We Are Doing

We are **not replacing** this project with TradingAgents. We are **adopting TradingAgents as the intelligence backbone** — its LangGraph multi-agent graph, specialized analyst roles, and Bull/Bear researcher debate — and **wrapping it with everything that makes our project production-grade and research-differentiated**:

| Layer | Source | Status |
|---|---|---|
| Multi-agent LLM graph (analyst → researcher → trader → risk → portfolio) | TradingAgents | 🆕 Adopt |
| Multi-LLM provider abstraction (GPT, Claude, Gemini, Grok, Ollama) | TradingAgents | 🆕 Adopt |
| Specialized analyst roles (Fundamentals, Sentiment, News, Technical) | TradingAgents | 🆕 Adopt |
| Bull/Bear researcher debate with configurable rounds | TradingAgents | 🆕 Adopt |
| Multi-source data ingestion (Yahoo Finance, SEC EDGAR, News) | Our project | ✅ Enhance |
| SQLite persistence (decisions, debates, portfolio state) | Our project | ✅ Enhance |
| React dashboard with real-time agent visualization | Our project | ✅ Enhance |
| HTML/PDF report generation | Our project | ✅ Enhance |
| Production deployment (Fly.io + Vercel) | Our project | ✅ Enhance |

### Research Differentiators (MTech Contribution)

After integration, our system will uniquely contribute:
1. **Richer data feeds** — SEC EDGAR + Yahoo Finance + News feeds into specialized analyst agents vs TradingAgents' single Alpha Vantage source
2. **Persistent agent memory** — All debate transcripts, decisions, and agent reasoning stored and queryable in SQLite
3. **Full-stack UI** — Real-time agent workflow visualization in React (TradingAgents is CLI-only)
4. **Production deployment** — Cloud-hosted, publicly accessible system with split core/ML strategy

---

## 2. Architecture Blueprint

### Target System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        REACT FRONTEND (Port 5173)                    │
│         Agent Progress View | Portfolio Dashboard | Report Viewer     │
└────────────────────────┬────────────────────────────────────────────┘
                         │ WebSocket / REST
┌────────────────────────▼────────────────────────────────────────────┐
│                    FastAPI / Flask Interface Layer                    │
│              interface/fast_api_server.py  (Port 5000)               │
└──────┬──────────────────────────────────────────────────────────────┘
       │
┌──────▼──────────────────────────────────────────────────────────────┐
│              TRADINGAGENTS GRAPH ENGINE (LangGraph)                   │
│         orchestration/trading_agents_graph.py                         │
│                                                                       │
│  ┌─────────────────── ANALYST TEAM ────────────────────────────┐     │
│  │  FundamentalsAgent  SentimentAgent  NewsAgent  TechAgent    │     │
│  │       │                  │              │           │        │     │
│  │  [SEC EDGAR]     [LLaMA-3+LLM]   [NewsFeeds]  [TimeGAN+    │     │
│  │  [YahooFin]      [Social Data]   [EDGAR]       Indicators]  │     │
│  └──────────────────────────┬────────────────────────────────────┘   │
│                             │                                         │
│  ┌─────────────── RESEARCHER TEAM ─────────────────────────────┐     │
│  │         BullResearcher ⟷ BearResearcher (N debate rounds)   │     │
│  └──────────────────────────┬────────────────────────────────────┘   │
│                             │                                         │
│  ┌──────────────── TRADER AGENT ────────────────────────────────┐    │
│  │          Synthesizes all analyst + researcher reports         │    │
│  └──────────────────────────┬────────────────────────────────────┘   │
│                             │                                         │
│  ┌──────── RISK MANAGEMENT TEAM ────┐  ┌── PORTFOLIO MANAGER ──┐    │
│  │   RiskAgent1 | RiskAgent2        │→ │  Approve / Reject      │    │
│  └──────────────────────────────────┘  └────────────┬───────────┘   │
└────────────────────────────────────────────────────┬─────────────────┘
                                                     │
┌────────────────────────────────────────────────────▼─────────────────┐
│                         OUR DATA ADAPTER LAYER                        │
│              ingestion/trading_agents_adapter.py                      │
│                                                                       │
│   YahooFinanceAdapter  │  SECEdgarAdapter  │  NewsAdapter             │
│   (→ Fundamentals)     │  (→ Fundamentals) │  (→ News Agent)          │
└───────────────────────────────────────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼───────────────────────────────────┐
│                        SQLITE PERSISTENCE LAYER                        │
│         database/agent_state_manager.py                                │
│                                                                        │
│   AgentRuns | DebateTranscripts | TradingDecisions | PortfolioState    │
└───────────────────────────────────────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼───────────────────────────────────┐
│                       REPORT GENERATION LAYER                          │
│         reports/agent_report_orchestrator.py                           │
│         Generates HTML/PDF from agent run data + decisions             │
└───────────────────────────────────────────────────────────────────────┘
```

---

## 3. Agent Task Assignments

> **Cursor Agents:** Assign one agent per Phase. Phases 1 and 2 must complete before Phases 3–6. Phases 3–6 can run in parallel once Phase 2 is complete.

| Cursor Agent | Phase | Key Files Owned | Depends On |
|---|---|---|---|
| **Agent-Alpha** | Phase 1 — Foundation | `pyproject.toml`, `config.py`, `.env.example` | None |
| **Agent-Beta** | Phase 2 — Core Graph | `orchestration/trading_agents_graph.py`, `orchestration/agents/` | Phase 1 |
| **Agent-Gamma** | Phase 3 — Data Adapters | `ingestion/trading_agents_adapter.py`, adapter classes | Phase 2 |
| **Agent-Delta** | Phase 4 — Persistence | `database/agent_state_manager.py`, new DB models | Phase 2 |
| **Agent-Epsilon** | Phase 5 — Frontend | `frontend/src/`, WebSocket endpoint | Phase 2 |
| **Agent-Zeta** | Phase 6 — Config & Deploy | `fly-core.toml`, `fly-ml.toml`, Dockerfile updates | Phase 1 |

---

## Phase 1 — Foundation Setup

**Owner: Agent-Alpha**  
**Goal:** Install TradingAgents as a dependency, update packaging and configuration to support multi-LLM providers.

### Task 1.1 — Add TradingAgents as Dependency

Edit `pyproject.toml`:

```toml
[project]
name = "financial-ai-system"
version = "2.0.0"
requires-python = ">=3.10"

[project.dependencies]
# Existing core deps
flask = ">=3.0"
fastapi = ">=0.110"
sqlalchemy = ">=2.0"
pydantic = ">=2.0"
pydantic-settings = ">=2.0"
python-dotenv = ">=1.0"
yfinance = ">=0.2"
requests = ">=2.31"
pandas = ">=2.0"
numpy = ">=1.26"

[project.optional-dependencies]
# Trading agents multi-agent framework
tradingagents = [
    "tradingagents @ git+https://github.com/TauricResearch/TradingAgents.git",
    "langgraph>=0.2",
    "langchain>=0.2",
    "langchain-openai>=0.1",
    "langchain-anthropic>=0.1",
    "langchain-google-genai>=0.1",
]

# Local LLM support
ml = [
    "ollama>=0.2",
    "transformers>=4.40",
    "torch>=2.2",
]

# Report generation
reports = [
    "reportlab>=4.0",
    "jinja2>=3.1",
    "weasyprint>=60.0",
]

# Full install
all = [
    "financial-ai-system[tradingagents,ml,reports]"
]
```

### Task 1.2 — Update Pydantic Config

Replace `config.py` entirely with a multi-LLM aware, TradingAgents-compatible config:

```python
# config.py
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Literal, Optional


LLMProvider = Literal["openai", "anthropic", "google", "xai", "openrouter", "ollama"]


class TradingAgentsConfig(BaseSettings):
    """Configuration for TradingAgents integration."""

    # LLM Provider Selection
    llm_provider: LLMProvider = Field(default="openai", description="Primary LLM provider")
    deep_think_llm: str = Field(default="gpt-4o", description="Model for complex reasoning (analyst/researcher agents)")
    quick_think_llm: str = Field(default="gpt-4o-mini", description="Model for quick tasks (summaries, routing)")
    
    # Debate Configuration
    max_debate_rounds: int = Field(default=2, ge=1, le=5, description="Bull/Bear researcher debate rounds")
    max_risk_discuss_rounds: int = Field(default=2, ge=1, le=5)
    
    # API Keys
    openai_api_key: Optional[str] = Field(default=None)
    anthropic_api_key: Optional[str] = Field(default=None)
    google_api_key: Optional[str] = Field(default=None)
    xai_api_key: Optional[str] = Field(default=None)
    openrouter_api_key: Optional[str] = Field(default=None)
    alpha_vantage_api_key: Optional[str] = Field(default=None)

    class Config:
        env_file = ".env"
        extra = "allow"


class DataIngestionConfig(BaseSettings):
    """Configuration for our multi-source data ingestion."""
    
    yahoo_finance_enabled: bool = True
    sec_edgar_enabled: bool = True
    news_feeds_enabled: bool = True
    news_api_key: Optional[str] = None
    data_cache_hours: int = Field(default=1, description="Hours to cache fetched data")

    class Config:
        env_file = ".env"
        extra = "allow"


class AppConfig(BaseSettings):
    """Top-level application configuration."""
    
    # Environment
    environment: Literal["development", "production"] = "development"
    debug: bool = False
    
    # Server
    host: str = "0.0.0.0"
    port: int = 5000
    frontend_url: str = "http://localhost:5173"
    
    # Database
    database_url: str = "sqlite:///./financial_ai.db"
    
    # Sub-configs (loaded separately)
    trading_agents: TradingAgentsConfig = Field(default_factory=TradingAgentsConfig)
    data_ingestion: DataIngestionConfig = Field(default_factory=DataIngestionConfig)

    class Config:
        env_file = ".env"
        extra = "allow"


# Singleton
config = AppConfig()
trading_agents_config = config.trading_agents
```

### Task 1.3 — Update `.env.example`

```bash
# ── LLM Providers ─────────────────────────────────────────
LLM_PROVIDER=openai                  # openai | anthropic | google | xai | openrouter | ollama
DEEP_THINK_LLM=gpt-4o               # Model for analyst/researcher agents
QUICK_THINK_LLM=gpt-4o-mini         # Model for routing and summaries
MAX_DEBATE_ROUNDS=2

# API Keys (set the one matching your LLM_PROVIDER)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=...
XAI_API_KEY=...
OPENROUTER_API_KEY=...

# ── Data Sources ───────────────────────────────────────────
ALPHA_VANTAGE_API_KEY=...
NEWS_API_KEY=...
YAHOO_FINANCE_ENABLED=true
SEC_EDGAR_ENABLED=true
NEWS_FEEDS_ENABLED=true
DATA_CACHE_HOURS=1

# ── Application ────────────────────────────────────────────
ENVIRONMENT=development
DEBUG=false
HOST=0.0.0.0
PORT=5000
FRONTEND_URL=http://localhost:5173
DATABASE_URL=sqlite:///./financial_ai.db
```

---

## Phase 2 — Core Agent Architecture

**Owner: Agent-Beta**  
**Goal:** Build the TradingAgents-powered LangGraph orchestration layer. This is the core engine change.

### Task 2.1 — Create New Orchestration Directory Structure

```
orchestration/
├── __init__.py
├── trading_agents_graph.py       # Main entry point — wraps TradingAgentsGraph
├── agents/
│   ├── __init__.py
│   ├── fundamentals_agent.py     # Uses our SEC EDGAR + Yahoo data
│   ├── sentiment_agent.py        # Uses our LLaMA-3 + LLM sentiment
│   ├── news_agent.py             # Uses our news ingestion
│   ├── technical_agent.py        # Uses TimeGAN + indicators
│   ├── researcher_bull.py        # Bull researcher (from TradingAgents)
│   ├── researcher_bear.py        # Bear researcher (from TradingAgents)
│   ├── trader_agent.py           # Trader decision agent
│   ├── risk_agent.py             # Risk management team
│   └── portfolio_manager.py      # Final approver
├── tools/
│   ├── __init__.py
│   ├── data_tools.py             # LangGraph tools wrapping our ingestion adapters
│   └── analysis_tools.py        # LangGraph tools wrapping our ML models
├── state/
│   ├── __init__.py
│   └── agent_state.py            # Shared LangGraph state TypedDict
└── langgraph_orchestrator.py     # LEGACY — keep for backward compat, delegates to trading_agents_graph.py
```

### Task 2.2 — Agent State Definition

Create `orchestration/state/agent_state.py`:

```python
from typing import TypedDict, Annotated, Sequence, Optional
from langchain_core.messages import BaseMessage
import operator


class AgentState(TypedDict):
    """Shared state across all agents in the TradingAgents graph."""

    # Input
    ticker: str
    trade_date: str

    # Data fetched by analyst agents
    fundamentals_data: dict
    sentiment_data: dict
    news_data: dict
    technical_data: dict

    # Agent reports
    fundamentals_report: str
    sentiment_report: str
    news_report: str
    technical_report: str

    # Researcher debate
    bull_thesis: str
    bear_thesis: str
    debate_rounds: int
    debate_transcript: Annotated[list[str], operator.add]

    # Trader
    trader_recommendation: str
    proposed_action: str        # BUY | SELL | HOLD
    proposed_quantity: float

    # Risk management
    risk_assessment: str
    risk_debate_transcript: Annotated[list[str], operator.add]

    # Portfolio manager decision
    final_decision: str
    decision_approved: bool
    decision_reasoning: str

    # Metadata
    run_id: str
    messages: Annotated[Sequence[BaseMessage], operator.add]
    current_agent: str
    iteration_count: int
```

### Task 2.3 — Main Graph Engine

Create `orchestration/trading_agents_graph.py`:

```python
"""
TradingAgentsGraph — Main orchestration engine.

Integrates TauricResearch/TradingAgents architecture with our
custom data ingestion, persistence, and reporting layers.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from langgraph.graph import StateGraph, END
from langchain_core.language_models import BaseChatModel

from orchestration.state.agent_state import AgentState
from orchestration.agents.fundamentals_agent import FundamentalsAgent
from orchestration.agents.sentiment_agent import SentimentAgent
from orchestration.agents.news_agent import NewsAgent
from orchestration.agents.technical_agent import TechnicalAgent
from orchestration.agents.researcher_bull import BullResearcher
from orchestration.agents.researcher_bear import BearResearcher
from orchestration.agents.trader_agent import TraderAgent
from orchestration.agents.risk_agent import RiskManagementAgent
from orchestration.agents.portfolio_manager import PortfolioManagerAgent
from config import trading_agents_config


class TradingAgentsGraph:
    """
    Multi-agent LLM trading analysis graph.
    
    Mirrors a real trading firm structure:
      Analyst Team → Researcher Debate → Trader → Risk Mgmt → Portfolio Manager
    
    Usage:
        graph = TradingAgentsGraph()
        state, decision = graph.propagate("AAPL", "2026-03-15")
    """

    def __init__(self, config: Optional[dict] = None, debug: bool = False):
        self.config = config or self._default_config()
        self.debug = debug
        self._llm = self._build_llm(deep=True)
        self._quick_llm = self._build_llm(deep=False)
        self._graph = self._build_graph()

    def _default_config(self) -> dict:
        return {
            "llm_provider": trading_agents_config.llm_provider,
            "deep_think_llm": trading_agents_config.deep_think_llm,
            "quick_think_llm": trading_agents_config.quick_think_llm,
            "max_debate_rounds": trading_agents_config.max_debate_rounds,
            "max_risk_discuss_rounds": trading_agents_config.max_risk_discuss_rounds,
        }

    def _build_llm(self, deep: bool = True) -> BaseChatModel:
        """Build LLM client based on configured provider."""
        provider = self.config["llm_provider"]
        model = self.config["deep_think_llm"] if deep else self.config["quick_think_llm"]

        if provider == "openai":
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(model=model, temperature=0.1)
        elif provider == "anthropic":
            from langchain_anthropic import ChatAnthropic
            return ChatAnthropic(model=model, temperature=0.1)
        elif provider == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(model=model, temperature=0.1)
        elif provider == "ollama":
            from langchain_community.chat_models import ChatOllama
            return ChatOllama(model=model, temperature=0.1)
        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")

    def _build_graph(self) -> StateGraph:
        """Construct the full LangGraph multi-agent workflow."""

        # Instantiate all agents
        fundamentals = FundamentalsAgent(self._llm, self.config)
        sentiment = SentimentAgent(self._llm, self.config)
        news = NewsAgent(self._llm, self.config)
        technical = TechnicalAgent(self._llm, self.config)
        bull = BullResearcher(self._llm, self.config)
        bear = BearResearcher(self._llm, self.config)
        trader = TraderAgent(self._llm, self.config)
        risk = RiskManagementAgent(self._llm, self.config)
        portfolio = PortfolioManagerAgent(self._llm, self.config)

        graph = StateGraph(AgentState)

        # ── Add analyst nodes (run in sequence, could be parallelized)
        graph.add_node("fundamentals_analyst", fundamentals.run)
        graph.add_node("sentiment_analyst", sentiment.run)
        graph.add_node("news_analyst", news.run)
        graph.add_node("technical_analyst", technical.run)

        # ── Add researcher debate nodes
        graph.add_node("bull_researcher", bull.run)
        graph.add_node("bear_researcher", bear.run)

        # ── Add execution nodes
        graph.add_node("trader", trader.run)
        graph.add_node("risk_management", risk.run)
        graph.add_node("portfolio_manager", portfolio.run)

        # ── Wire the graph ─────────────────────────────────────
        graph.set_entry_point("fundamentals_analyst")

        # Analyst team runs sequentially
        graph.add_edge("fundamentals_analyst", "sentiment_analyst")
        graph.add_edge("sentiment_analyst", "news_analyst")
        graph.add_edge("news_analyst", "technical_analyst")
        graph.add_edge("technical_analyst", "bull_researcher")

        # Debate loop: bull → bear → bull (up to max_debate_rounds)
        graph.add_conditional_edges(
            "bull_researcher",
            self._should_continue_debate,
            {"continue": "bear_researcher", "done": "trader"}
        )
        graph.add_edge("bear_researcher", "bull_researcher")

        # Execution chain
        graph.add_edge("trader", "risk_management")

        graph.add_conditional_edges(
            "risk_management",
            self._risk_approved,
            {"approved": "portfolio_manager", "rejected": "trader"}
        )
        graph.add_edge("portfolio_manager", END)

        return graph.compile()

    def _should_continue_debate(self, state: AgentState) -> str:
        max_rounds = self.config.get("max_debate_rounds", 2)
        return "continue" if state["debate_rounds"] < max_rounds else "done"

    def _risk_approved(self, state: AgentState) -> str:
        return "approved" if state.get("decision_approved", False) else "rejected"

    def propagate(self, ticker: str, trade_date: str) -> tuple[AgentState, str]:
        """
        Run the full multi-agent analysis for a ticker on a given date.
        
        Returns:
            (final_state, decision_string)
        """
        initial_state: AgentState = {
            "ticker": ticker,
            "trade_date": trade_date,
            "run_id": str(uuid.uuid4()),
            "debate_rounds": 0,
            "debate_transcript": [],
            "risk_debate_transcript": [],
            "messages": [],
            "current_agent": "fundamentals_analyst",
            "iteration_count": 0,
            # All other fields will be populated by agents
        }

        if self.debug:
            print(f"\n{'='*60}")
            print(f"TradingAgentsGraph.propagate({ticker}, {trade_date})")
            print(f"Run ID: {initial_state['run_id']}")
            print(f"Config: {self.config}")
            print(f"{'='*60}\n")

        final_state = self._graph.invoke(initial_state)
        decision = final_state.get("final_decision", "No decision reached.")

        return final_state, decision
```

### Task 2.4 — Base Agent Class

Create `orchestration/agents/__init__.py` and a base class all agents inherit from:

```python
# orchestration/agents/base_agent.py
from abc import ABC, abstractmethod
from langchain_core.language_models import BaseChatModel
from orchestration.state.agent_state import AgentState


class BaseAgent(ABC):
    """Base class for all TradingAgents-style agents."""

    def __init__(self, llm: BaseChatModel, config: dict):
        self.llm = llm
        self.config = config

    @abstractmethod
    def run(self, state: AgentState) -> AgentState:
        """Execute this agent's logic and return updated state."""
        ...

    def _update_state(self, state: AgentState, **kwargs) -> AgentState:
        return {**state, **kwargs}
```

### Task 2.5 — Implement All Analyst Agents

**Implement each of the following files** following the same pattern. Show the full implementation for `FundamentalsAgent` — the others follow the same structure:

```python
# orchestration/agents/fundamentals_agent.py
from orchestration.agents.base_agent import BaseAgent
from orchestration.state.agent_state import AgentState
from ingestion.trading_agents_adapter import get_fundamentals_data
from langchain_core.messages import HumanMessage


FUNDAMENTALS_SYSTEM_PROMPT = """
You are a senior Fundamentals Analyst at a top-tier trading firm.
Your job is to evaluate company financials, SEC filings, earnings data, 
valuation metrics, and identify intrinsic value vs market price discrepancies.

Analyze the provided financial data and produce a structured report covering:
1. Revenue & earnings trends (last 4 quarters)
2. Balance sheet health (debt/equity, current ratio)
3. Valuation metrics (P/E, P/B, EV/EBITDA) vs sector peers
4. Key risks identified in SEC filings (10-K, 10-Q)
5. Fundamental verdict: Undervalued / Fairly Valued / Overvalued

Be specific, cite numbers, and be decisive in your assessment.
"""


class FundamentalsAgent(BaseAgent):
    """
    Fundamentals Analyst Agent.
    
    Data sources: SEC EDGAR (10-K, 10-Q), Yahoo Finance (financials)
    Output: Fundamental analysis report → state["fundamentals_report"]
    """

    def run(self, state: AgentState) -> AgentState:
        ticker = state["ticker"]
        trade_date = state["trade_date"]

        # Fetch data via our adapter (bridges to our ingestion layer)
        fundamentals_data = get_fundamentals_data(ticker, trade_date)

        # Build prompt with real data
        prompt = f"""
        Analyze the fundamentals for {ticker} as of {trade_date}.
        
        Financial Data:
        {fundamentals_data}
        
        Produce a comprehensive fundamentals analysis report.
        """

        response = self.llm.invoke([
            HumanMessage(content=FUNDAMENTALS_SYSTEM_PROMPT + "\n\n" + prompt)
        ])

        report = response.content

        return self._update_state(
            state,
            fundamentals_data=fundamentals_data,
            fundamentals_report=report,
            current_agent="sentiment_analyst"
        )
```

**Repeat this pattern for:**
- `sentiment_agent.py` → calls `get_sentiment_data()` from adapter, produces `sentiment_report`
- `news_agent.py` → calls `get_news_data()`, produces `news_report`
- `technical_agent.py` → calls `get_technical_data()` (TimeGAN + indicators), produces `technical_report`

### Task 2.6 — Implement Researcher Debate Agents

```python
# orchestration/agents/researcher_bull.py
from orchestration.agents.base_agent import BaseAgent
from orchestration.state.agent_state import AgentState
from langchain_core.messages import HumanMessage


BULL_SYSTEM_PROMPT = """
You are a Bullish Researcher at a trading firm. Your role is to build 
the strongest possible investment case FOR buying this stock.

Review all analyst reports provided and construct a compelling bull thesis.
Counter any bear arguments you've seen. Be rigorous but advocate for the 
bullish position. Structure your argument with: 
1. Core thesis (1 sentence)
2. Top 3 bullish catalysts with evidence  
3. Counter-argument to current bear position (if any)
4. Conviction level (High / Medium / Low) and why
"""


class BullResearcher(BaseAgent):

    def run(self, state: AgentState) -> AgentState:
        context = f"""
        Analyst Reports:
        FUNDAMENTALS: {state.get('fundamentals_report', 'N/A')}
        SENTIMENT: {state.get('sentiment_report', 'N/A')}
        NEWS: {state.get('news_report', 'N/A')}
        TECHNICAL: {state.get('technical_report', 'N/A')}
        
        Bear's Previous Argument: {state.get('bear_thesis', 'No bear argument yet.')}
        Current debate round: {state.get('debate_rounds', 0) + 1}
        """

        response = self.llm.invoke([
            HumanMessage(content=BULL_SYSTEM_PROMPT + "\n\n" + context)
        ])

        bull_thesis = response.content
        transcript_entry = f"[Round {state['debate_rounds']+1}] BULL:\n{bull_thesis}"

        return self._update_state(
            state,
            bull_thesis=bull_thesis,
            debate_rounds=state["debate_rounds"] + 1,
            debate_transcript=[transcript_entry],
        )
```

---

## Phase 3 — Data Adapter Layer

**Owner: Agent-Gamma**  
**Goal:** Bridge our existing multi-source ingestion pipeline into TradingAgents' analyst agents via a clean adapter interface.

### Task 3.1 — Create the Adapter Module

Create `ingestion/trading_agents_adapter.py`:

```python
"""
TradingAgents Data Adapter

Bridges our production-grade multi-source ingestion layer (Yahoo Finance,
SEC EDGAR, News) into the format expected by TradingAgents analyst agents.

This is our primary research differentiator over vanilla TradingAgents
which only uses Alpha Vantage.
"""
from __future__ import annotations

import functools
from datetime import datetime, timedelta
from typing import Optional
import json

from ingestion.yahoo_finance_ingestion import YahooFinanceIngestion
from ingestion.sec_edgar_ingestion import SECEdgarIngestion
from ingestion.news_ingestion import NewsIngestion
from config import config


# ── Cache decorator ────────────────────────────────────────────────────
def cached_fetch(hours: int = 1):
    """Simple in-memory cache to avoid redundant API calls within a run."""
    cache = {}
    def decorator(func):
        @functools.wraps(func)
        def wrapper(ticker: str, date: str, *args, **kwargs):
            key = f"{func.__name__}:{ticker}:{date}"
            if key in cache:
                cached_time, cached_data = cache[key]
                if (datetime.now() - cached_time).seconds < hours * 3600:
                    return cached_data
            result = func(ticker, date, *args, **kwargs)
            cache[key] = (datetime.now(), result)
            return result
        return wrapper
    return decorator


# ── Fundamentals Data (SEC EDGAR + Yahoo Finance) ──────────────────────
@cached_fetch(hours=config.data_ingestion.data_cache_hours)
def get_fundamentals_data(ticker: str, date: str) -> dict:
    """
    Fetch fundamental data for a ticker.
    Sources: SEC EDGAR (10-K, 10-Q filings) + Yahoo Finance (financials)
    """
    result = {
        "ticker": ticker,
        "date": date,
        "source": "SEC EDGAR + Yahoo Finance",
        "financials": {},
        "sec_filings": {},
        "valuation": {},
    }

    # Yahoo Finance financials
    try:
        yf = YahooFinanceIngestion()
        result["financials"] = yf.get_financials(ticker)
        result["valuation"] = yf.get_valuation_metrics(ticker)
    except Exception as e:
        result["financials_error"] = str(e)

    # SEC EDGAR filings
    if config.data_ingestion.sec_edgar_enabled:
        try:
            sec = SECEdgarIngestion()
            result["sec_filings"] = sec.get_recent_filings(ticker, filing_types=["10-K", "10-Q"])
        except Exception as e:
            result["sec_filings_error"] = str(e)

    return result


# ── Sentiment Data (LLaMA-3 + Social) ─────────────────────────────────
@cached_fetch(hours=1)
def get_sentiment_data(ticker: str, date: str) -> dict:
    """
    Fetch and pre-score sentiment data for a ticker.
    Sources: Financial news, social media, analyst ratings
    """
    result = {
        "ticker": ticker,
        "date": date,
        "source": "News + Social + Analyst Ratings",
        "sentiment_scores": {},
        "social_data": {},
        "analyst_ratings": {},
    }

    try:
        news = NewsIngestion()
        articles = news.get_articles(ticker, days_back=7)
        # Pre-score with our LLaMA sentiment model
        from models.llama_sentiment import LlamaSentimentModel
        model = LlamaSentimentModel()
        result["sentiment_scores"] = model.batch_score(articles)
        result["raw_article_count"] = len(articles)
    except Exception as e:
        result["sentiment_error"] = str(e)

    return result


# ── News Data ──────────────────────────────────────────────────────────
@cached_fetch(hours=1)
def get_news_data(ticker: str, date: str) -> dict:
    """
    Fetch recent news and macroeconomic indicators for a ticker.
    Sources: NewsAPI, financial news feeds, SEC press releases
    """
    result = {
        "ticker": ticker,
        "date": date,
        "source": "NewsAPI + SEC Press Releases",
        "articles": [],
        "macro_indicators": {},
    }

    try:
        news = NewsIngestion()
        result["articles"] = news.get_articles(ticker, days_back=14)
        result["macro_indicators"] = news.get_macro_indicators()
    except Exception as e:
        result["news_error"] = str(e)

    return result


# ── Technical Data (TimeGAN + Indicators) ─────────────────────────────
@cached_fetch(hours=1)
def get_technical_data(ticker: str, date: str) -> dict:
    """
    Compute technical indicators and TimeGAN predictions for a ticker.
    Sources: Yahoo Finance OHLCV + our TimeGAN model
    """
    result = {
        "ticker": ticker,
        "date": date,
        "source": "Yahoo Finance OHLCV + TimeGAN",
        "ohlcv": {},
        "indicators": {},
        "timegan_prediction": {},
    }

    try:
        yf = YahooFinanceIngestion()
        result["ohlcv"] = yf.get_ohlcv(ticker, days_back=90)
        result["indicators"] = yf.compute_indicators(ticker)  # MACD, RSI, BB, etc.
    except Exception as e:
        result["technical_error"] = str(e)

    # TimeGAN synthetic data prediction
    try:
        from models.timegan_model import TimeGANModel
        model = TimeGANModel()
        result["timegan_prediction"] = model.predict(ticker)
    except Exception as e:
        result["timegan_error"] = str(e)

    return result
```

### Task 3.2 — LangGraph Tool Wrappers

Create `orchestration/tools/data_tools.py` — these expose our adapters as LangGraph-compatible tools:

```python
from langchain_core.tools import tool
from ingestion.trading_agents_adapter import (
    get_fundamentals_data, get_sentiment_data, get_news_data, get_technical_data
)


@tool
def fetch_fundamentals(ticker: str, date: str) -> str:
    """Fetch fundamental financial data for a stock ticker from SEC EDGAR and Yahoo Finance."""
    import json
    data = get_fundamentals_data(ticker, date)
    return json.dumps(data, indent=2, default=str)


@tool
def fetch_sentiment(ticker: str, date: str) -> str:
    """Fetch and score market sentiment data for a stock ticker."""
    import json
    data = get_sentiment_data(ticker, date)
    return json.dumps(data, indent=2, default=str)


@tool
def fetch_news(ticker: str, date: str) -> str:
    """Fetch recent news articles and macroeconomic indicators for a stock ticker."""
    import json
    data = get_news_data(ticker, date)
    return json.dumps(data, indent=2, default=str)


@tool
def fetch_technicals(ticker: str, date: str) -> str:
    """Fetch technical indicators and TimeGAN predictions for a stock ticker."""
    import json
    data = get_technical_data(ticker, date)
    return json.dumps(data, indent=2, default=str)
```

---

## Phase 4 — Persistence & State Layer

**Owner: Agent-Delta**  
**Goal:** Extend the SQLite database layer to persist all agent runs, debate transcripts, trading decisions, and portfolio state.

### Task 4.1 — New Database Models

Add to `database/models.py`:

```python
from sqlalchemy import Column, String, Float, Boolean, DateTime, Text, JSON, Integer, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid

Base = declarative_base()


class AgentRun(Base):
    """Records each complete TradingAgents graph execution."""
    __tablename__ = "agent_runs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    ticker = Column(String(20), nullable=False, index=True)
    trade_date = Column(String(20), nullable=False)
    llm_provider = Column(String(50))
    deep_think_llm = Column(String(100))
    quick_think_llm = Column(String(100))
    max_debate_rounds = Column(Integer)
    status = Column(String(20), default="running")  # running | completed | failed
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    # Relationships
    decisions = relationship("TradingDecision", back_populates="run")
    debate_transcript = relationship("DebateTranscript", back_populates="run")
    analyst_reports = relationship("AnalystReport", back_populates="run")


class AnalystReport(Base):
    """Stores individual analyst agent reports for each run."""
    __tablename__ = "analyst_reports"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, ForeignKey("agent_runs.id"), nullable=False, index=True)
    agent_type = Column(String(50))   # fundamentals | sentiment | news | technical
    report_content = Column(Text)
    raw_data = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("AgentRun", back_populates="analyst_reports")


class DebateTranscript(Base):
    """Stores Bull/Bear researcher debate transcripts."""
    __tablename__ = "debate_transcripts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, ForeignKey("agent_runs.id"), nullable=False, index=True)
    debate_type = Column(String(20))   # researcher | risk
    round_number = Column(Integer)
    agent_role = Column(String(20))    # bull | bear | risk_agent | portfolio_manager
    content = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("AgentRun", back_populates="debate_transcript")


class TradingDecision(Base):
    """Stores final trading decisions from the Portfolio Manager."""
    __tablename__ = "trading_decisions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, ForeignKey("agent_runs.id"), nullable=False, index=True)
    ticker = Column(String(20), nullable=False, index=True)
    trade_date = Column(String(20), nullable=False)
    action = Column(String(10))         # BUY | SELL | HOLD
    quantity = Column(Float, nullable=True)
    confidence = Column(Float, nullable=True)
    reasoning = Column(Text)
    approved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("AgentRun", back_populates="decisions")


class PortfolioState(Base):
    """Tracks current portfolio positions."""
    __tablename__ = "portfolio_state"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    ticker = Column(String(20), unique=True, nullable=False)
    quantity = Column(Float, default=0)
    avg_entry_price = Column(Float, nullable=True)
    last_decision_id = Column(String, ForeignKey("trading_decisions.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
```

### Task 4.2 — Agent State Manager

Create `database/agent_state_manager.py`:

```python
"""
AgentStateManager — Persists TradingAgents graph state to SQLite.

Called after each agent run to save all agent outputs, debate transcripts,
and final decisions for analytics, reporting, and audit trail purposes.
"""
from datetime import datetime
from sqlalchemy.orm import Session
from database.models import AgentRun, AnalystReport, DebateTranscript, TradingDecision
from database.db_manager import get_session
from orchestration.state.agent_state import AgentState


class AgentStateManager:

    def save_run(self, state: AgentState, status: str = "completed") -> str:
        """Persist a complete agent run to the database."""
        with get_session() as session:
            # Save the run record
            run = AgentRun(
                id=state["run_id"],
                ticker=state["ticker"],
                trade_date=state["trade_date"],
                status=status,
                completed_at=datetime.utcnow()
            )
            session.add(run)

            # Save analyst reports
            for agent_type in ["fundamentals", "sentiment", "news", "technical"]:
                report_content = state.get(f"{agent_type}_report")
                raw_data = state.get(f"{agent_type}_data")
                if report_content:
                    session.add(AnalystReport(
                        run_id=state["run_id"],
                        agent_type=agent_type,
                        report_content=report_content,
                        raw_data=raw_data
                    ))

            # Save debate transcripts
            for i, entry in enumerate(state.get("debate_transcript", [])):
                session.add(DebateTranscript(
                    run_id=state["run_id"],
                    debate_type="researcher",
                    round_number=i + 1,
                    content=entry
                ))

            # Save trading decision
            if state.get("final_decision"):
                session.add(TradingDecision(
                    run_id=state["run_id"],
                    ticker=state["ticker"],
                    trade_date=state["trade_date"],
                    action=state.get("proposed_action", "HOLD"),
                    quantity=state.get("proposed_quantity"),
                    reasoning=state.get("decision_reasoning"),
                    approved=state.get("decision_approved", False)
                ))

            session.commit()

        return state["run_id"]

    def get_run_history(self, ticker: str = None, limit: int = 50) -> list[dict]:
        """Retrieve recent agent runs, optionally filtered by ticker."""
        with get_session() as session:
            query = session.query(AgentRun)
            if ticker:
                query = query.filter(AgentRun.ticker == ticker)
            runs = query.order_by(AgentRun.created_at.desc()).limit(limit).all()
            return [
                {
                    "run_id": r.id,
                    "ticker": r.ticker,
                    "trade_date": r.trade_date,
                    "status": r.status,
                    "created_at": r.created_at.isoformat()
                }
                for r in runs
            ]
```

### Task 4.3 — Wire Persistence into the Graph

Update `orchestration/trading_agents_graph.py` `propagate()` method to call `AgentStateManager`:

```python
def propagate(self, ticker: str, trade_date: str) -> tuple[AgentState, str]:
    # ... existing code ...
    
    final_state = self._graph.invoke(initial_state)
    decision = final_state.get("final_decision", "No decision reached.")

    # Persist to SQLite
    from database.agent_state_manager import AgentStateManager
    AgentStateManager().save_run(final_state, status="completed")

    return final_state, decision
```

---

## Phase 5 — Frontend & Reports Integration

**Owner: Agent-Epsilon**  
**Goal:** Update the React dashboard to visualize the multi-agent workflow in real-time, and connect report generation to agent run outputs.

### Task 5.1 — New API Endpoints

Add to `interface/fast_api_server.py`:

```python
from fastapi import FastAPI, BackgroundTasks, WebSocket
from orchestration.trading_agents_graph import TradingAgentsGraph
from database.agent_state_manager import AgentStateManager
from config import config

app = FastAPI(title="Financial AI System API v2.0")

# ── Run Analysis ───────────────────────────────────────────────────────
@app.post("/api/v2/analyze")
async def run_analysis(
    ticker: str,
    trade_date: str,
    llm_provider: str = None,
    background_tasks: BackgroundTasks = None
):
    """Trigger a full multi-agent analysis run."""
    graph_config = None
    if llm_provider:
        graph_config = {"llm_provider": llm_provider}

    graph = TradingAgentsGraph(config=graph_config, debug=config.debug)
    
    # Run in background for async response
    background_tasks.add_task(_run_analysis_task, graph, ticker, trade_date)
    
    return {"status": "started", "ticker": ticker, "trade_date": trade_date}


async def _run_analysis_task(graph, ticker, trade_date):
    state, decision = graph.propagate(ticker, trade_date)
    return state


# ── Run History ────────────────────────────────────────────────────────
@app.get("/api/v2/runs")
async def get_run_history(ticker: str = None, limit: int = 20):
    return AgentStateManager().get_run_history(ticker=ticker, limit=limit)


@app.get("/api/v2/runs/{run_id}")
async def get_run_detail(run_id: str):
    """Get detailed agent run including all reports and debate transcript."""
    manager = AgentStateManager()
    return manager.get_run_detail(run_id)


# ── Reports ────────────────────────────────────────────────────────────
@app.post("/api/v2/reports/{run_id}")
async def generate_report(run_id: str, format: str = "html"):
    """Generate HTML or PDF report for a completed agent run."""
    from reports.agent_report_orchestrator import AgentReportOrchestrator
    orchestrator = AgentReportOrchestrator()
    report_path = orchestrator.generate(run_id, format=format)
    return {"report_path": report_path, "run_id": run_id}


# ── WebSocket for real-time agent progress ─────────────────────────────
@app.websocket("/ws/analysis/{run_id}")
async def analysis_websocket(websocket: WebSocket, run_id: str):
    await websocket.accept()
    # Stream agent progress events to frontend
    # Implementation: use a shared event queue updated by each agent node
    ...
```

### Task 5.2 — React Components to Build/Update

Create or update the following React components in `frontend/src/`:

**`components/AgentWorkflowView.jsx`** — Visualizes the live agent graph  
Show a flow diagram with nodes for: Fundamentals → Sentiment → News → Technical → Bull/Bear Debate → Trader → Risk → Portfolio  
Each node shows: status (pending/running/complete), agent output summary

**`components/DebateViewer.jsx`** — Shows Bull/Bear debate transcript  
Renders the full debate with alternating Bull (green) and Bear (red) argument cards, round-by-round

**`components/DecisionPanel.jsx`** — Shows final Portfolio Manager decision  
BUY/SELL/HOLD with confidence, reasoning, and the full decision chain

**`components/RunHistory.jsx`** — Table of past analysis runs  
Columns: Ticker, Date, Action, Confidence, LLM Used, Timestamp  
Click-through to full run detail

**`pages/AnalysisPage.jsx`** — Main analysis trigger page  
Form: Ticker input, Date picker, LLM Provider dropdown (OpenAI/Anthropic/Google/Ollama)  
Submit → shows AgentWorkflowView with live progress via WebSocket

### Task 5.3 — Update Report Orchestrator

Create `reports/agent_report_orchestrator.py`:

```python
"""
AgentReportOrchestrator — Generates HTML/PDF reports from agent run data.

Pulls persisted agent run data from SQLite and renders it using Jinja2 templates.
"""
from jinja2 import Environment, FileSystemLoader
from database.agent_state_manager import AgentStateManager
import os


class AgentReportOrchestrator:

    def __init__(self):
        self.manager = AgentStateManager()
        self.template_dir = os.path.join(os.path.dirname(__file__), "templates")
        self.env = Environment(loader=FileSystemLoader(self.template_dir))

    def generate(self, run_id: str, format: str = "html") -> str:
        """Generate a report for a completed agent run."""
        run_data = self.manager.get_run_detail(run_id)
        template = self.env.get_template("agent_report.html")
        html_content = template.render(**run_data)

        output_path = f"reports/output/report_{run_id}.{format}"
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        if format == "html":
            with open(output_path, "w") as f:
                f.write(html_content)
        elif format == "pdf":
            from weasyprint import HTML
            HTML(string=html_content).write_pdf(output_path)

        return output_path
```

---

## Phase 6 — Multi-LLM Config & Deployment

**Owner: Agent-Zeta**  
**Goal:** Update Docker builds and Fly.io configs to support multi-LLM provider deployment with minimal image sizes.

### Task 6.1 — Update Multi-Stage Dockerfile

```dockerfile
# Dockerfile.core — Lightweight: Flask/FastAPI + ingestion only
FROM python:3.11-slim as base
WORKDIR /app
COPY pyproject.toml .
RUN pip install -e ".[tradingagents]" --no-cache-dir

FROM base as core
COPY . .
EXPOSE 5000
CMD ["python", "-m", "uvicorn", "interface.fast_api_server:app", "--host", "0.0.0.0", "--port", "5000"]

# Dockerfile.ml — Full stack: includes Ollama/LLaMA support
FROM base as ml
RUN pip install -e ".[tradingagents,ml]" --no-cache-dir
COPY . .
EXPOSE 5000
CMD ["python", "-m", "uvicorn", "interface.fast_api_server:app", "--host", "0.0.0.0", "--port", "5000"]
```

### Task 6.2 — Update Fly.io Configs

```toml
# fly-core.toml — For cloud LLM providers (OpenAI, Anthropic, Google)
[env]
  LLM_PROVIDER = "openai"
  DEEP_THINK_LLM = "gpt-4o"
  QUICK_THINK_LLM = "gpt-4o-mini"
  MAX_DEBATE_ROUNDS = "2"

[[secrets]]
  OPENAI_API_KEY = ""
  ANTHROPIC_API_KEY = ""
  ALPHA_VANTAGE_API_KEY = ""
  NEWS_API_KEY = ""
```

```toml
# fly-ml.toml — For local Ollama LLM support
[env]
  LLM_PROVIDER = "ollama"
  DEEP_THINK_LLM = "llama3"
  QUICK_THINK_LLM = "llama3"
  MAX_DEBATE_ROUNDS = "1"
```

---

## File-by-File Change Map

> Full inventory of every file being created, modified, or deprecated.

### 🆕 New Files

```
orchestration/trading_agents_graph.py          # Main graph engine
orchestration/state/agent_state.py             # Shared LangGraph state
orchestration/agents/base_agent.py             # Abstract base
orchestration/agents/fundamentals_agent.py
orchestration/agents/sentiment_agent.py
orchestration/agents/news_agent.py
orchestration/agents/technical_agent.py
orchestration/agents/researcher_bull.py
orchestration/agents/researcher_bear.py
orchestration/agents/trader_agent.py
orchestration/agents/risk_agent.py
orchestration/agents/portfolio_manager.py
orchestration/tools/data_tools.py
orchestration/tools/analysis_tools.py
ingestion/trading_agents_adapter.py            # Data bridge layer
database/agent_state_manager.py                # Run persistence
reports/agent_report_orchestrator.py           # Report from run data
reports/templates/agent_report.html            # Jinja2 report template
frontend/src/components/AgentWorkflowView.jsx
frontend/src/components/DebateViewer.jsx
frontend/src/components/DecisionPanel.jsx
frontend/src/components/RunHistory.jsx
frontend/src/pages/AnalysisPage.jsx
```

### ✏️ Modified Files

```
config.py                         # Add TradingAgentsConfig, multi-LLM support
pyproject.toml                    # Add tradingagents optional dependency group
.env.example                      # Add all new env vars
database/models.py                # Add AgentRun, AnalystReport, DebateTranscript, TradingDecision, PortfolioState
interface/fast_api_server.py      # Add /api/v2/* endpoints + WebSocket
Dockerfile                        # Multi-stage: core + ml targets
fly-core.toml                     # Updated env vars
fly-ml.toml                       # Updated env vars
```

### 🗄️ Deprecated (Keep for backward compat, do not delete)

```
orchestration/langgraph_orchestrator.py   # Delegate to trading_agents_graph.py
models/main_model_orchestrator.py         # Keep, but wire outputs into agents via adapter
```

---

## Testing Strategy

### Unit Tests — One per Agent

```
tests/
├── test_fundamentals_agent.py     # Mock adapter, assert report structure
├── test_sentiment_agent.py
├── test_news_agent.py
├── test_technical_agent.py
├── test_researcher_debate.py      # Assert debate round increments
├── test_trader_agent.py
├── test_risk_agent.py
├── test_portfolio_manager.py
├── test_trading_agents_graph.py   # End-to-end with mocked LLM
├── test_data_adapter.py           # Assert adapter returns expected structure
└── test_agent_state_manager.py    # Assert DB persistence
```

### Integration Test

```python
# tests/test_integration.py
def test_full_propagate():
    """End-to-end test: AAPL analysis with mocked LLM responses."""
    from orchestration.trading_agents_graph import TradingAgentsGraph
    from unittest.mock import patch
    
    with patch("langchain_openai.ChatOpenAI.invoke") as mock_llm:
        mock_llm.return_value.content = "Mock analyst report"
        graph = TradingAgentsGraph(debug=True)
        state, decision = graph.propagate("AAPL", "2026-03-15")
        
        assert state["ticker"] == "AAPL"
        assert state["fundamentals_report"] is not None
        assert state["debate_rounds"] > 0
        assert decision is not None
```

---

## Constraints & Rules

> **All Cursor agents must follow these rules throughout implementation.**

1. **Never delete existing ingestion code.** Our Yahoo Finance, SEC EDGAR, and news ingestion modules are core differentiators. Only extend them.

2. **Preserve backward compatibility.** `python start_system.py` and `python main.py --mode stock` must still work after all changes.

3. **Pydantic for all config.** No raw `os.environ.get()` calls outside `config.py`. All new config options go through `AppConfig`.

4. **Type hints everywhere.** All new Python files must have complete type annotations. Use `from __future__ import annotations`.

5. **One agent = one file.** Each analyst/researcher/trader agent gets its own file under `orchestration/agents/`. No combining agents.

6. **LLM provider is runtime config, not hardcoded.** No LLM provider or model name should be hardcoded outside `config.py` or `.env`.

7. **All DB operations use context managers.** `with get_session() as session:` — no session.commit() in caller code.

8. **Frontend uses existing React + Vite setup.** No changes to build tooling or package.json structure unless strictly necessary.

9. **Document every agent's data contract.** Each agent file must have a docstring specifying its input state keys and output state keys.

10. **This is a research system, not a live trading system.** No real order execution. Portfolio state is simulated for research/analysis purposes only.

---

## Quick Reference — Key Commands After Integration

```bash
# Install with TradingAgents support
pip install -e ".[tradingagents]"

# Run a quick analysis
python -c "
from orchestration.trading_agents_graph import TradingAgentsGraph
graph = TradingAgentsGraph(debug=True)
state, decision = graph.propagate('AAPL', '2026-03-15')
print(decision)
"

# Start full system
python start_system.py

# Run tests
pytest tests/ -v

# Deploy core (cloud LLM)
fly deploy -c fly-core.toml

# Deploy ML (local LLM)
fly deploy -c fly-ml.toml
```

---

*Generated: March 2026 | MTech Project — Financial AI System v2.0*  
*Architecture baseline: [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents)*
