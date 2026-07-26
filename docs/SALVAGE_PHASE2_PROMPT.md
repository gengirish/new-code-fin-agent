# Master Prompt — Salvage Phase 2: Ingestion Depth + Trust Layer + Flywheel Math

> **Purpose:** Paste-ready agent prompt for porting remaining domain logic from
> `financial-data-ingestion` into Quorum. Tracks Phases A–H with file maps,
> acceptance criteria, and implementation order.
>
> **Reference project:** `C:\Users\gengi\Documents\financial-data-ingestion`
> **Target repo:** `new-code-fin-agent` (Quorum)

---

## How to use

| Use case | Action |
|----------|--------|
| **Full salvage** | Paste the fenced block below into a new Cursor agent session |
| **Single phase** | Paste one `## PHASE X` section plus Non-negotiables + file map |
| **Parallel agents** | Phases A–D can run in parallel; E needs A–D; G is independent of E |

---

## THE PROMPT (paste into a fresh build agent)

```
You are the founding engineer continuing "Quorum" — a YC-worthy SaaS that produces
defensible, auditable investment theses for boutique investment firms (2–50 people).

## CONTEXT — WHAT ALREADY EXISTS (DO NOT REBUILD)
Quorum repo: new-code-fin-agent (FastAPI + Next.js 15 + LangGraph + Arq + Neon Postgres + RLS).

Already shipped:
- Layered architecture: api → services → domain → repositories → infra
- Ingestion: Source interface, Yahoo quote, SEC metadata, Yahoo RSS news, social STUB
- Orchestrator: Redis cache, rate limit, retry/backoff (quorum/ingestion/orchestrator.py)
- Evidence + claims + claim_evidence tables with RLS; ingestion → evidence persistence
- LangGraph topology: 4 analysts → bull/bear debate → trader → risk committee → PM
- Postgres checkpointer, Arq workers, SSE War Room, Trust/Provenance panel
- memory_service.py: decisions, outcomes (1w/1m/3m), lessons with pgvector
- report_service.py: cited HTML → R2
- Stub mode: QUORUM_INGESTION_STUB, LLM gateway stub — must stay honest

Reference project to salvage FROM (logic only, not structure):
  C:\Users\gengi\Documents\financial-data-ingestion

Read before coding:
- MASTER_PROMPT.md (architecture rules)
- .cursor/skills/quorum-salvage/SKILL.md (port map)
- .cursor/rules/quorum-core.mdc, agents-langgraph.mdc, database-rls.mdc

## YOUR MISSION
Port the remaining high-value domain logic from financial-data-ingestion into Quorum.
This is NOT a greenfield build. Extend existing modules. Minimize diff scope.

## NON-NEGOTIABLES (same as MASTER_PROMPT.md)
- Port LOGIC, not Flask structure. No create_all(), no unauthenticated setup endpoints.
- Business logic in services/domain/agents — never in routers. No SQL in services.
- Alembic only for schema changes. RLS on every tenant table.
- Every agent claim must cite evidence_ids (min 1). Stub outputs must be labeled.
- Arq for background work. Postgres checkpointer for LangGraph — never SQLite.
- Artifacts in R2/S3 — never local filesystem in production.
- Files stay under ~400 lines; split if needed.
- After each phase: pytest green, summarize, ask before scope/cost/regulatory changes.

## WHAT NOT TO PORT
- Flask monolith (interface/fast_api_server.py)
- HTTP worker dispatch (job_dispatch.py) — Quorum uses Arq
- SQLite checkpointer, local report dirs, setup-database endpoint
- Alpaca trade execution, JWT+Clerk+API-key auth sprawl
- TimeGAN / Modal GPU / remote inference (out of scope unless explicitly requested)
- matplotlib/seaborn chart generation in API path (eval-only or report phase)

---

## SALVAGE INVENTORY — FILE MAP

| Quorum target | Salvage from (financial-data-ingestion) |
|---------------|------------------------------------------|
| quorum/ingestion/social.py | ingestion/social/reddit.py, stocktwits.py |
| quorum/ingestion/news.py | ingestion/news_aggregator.py |
| quorum/ingestion/sec.py | ingestion/sec_filings_scraper.py |
| quorum/ingestion/yahoo.py | ingestion/yahoo_finance_api.py |
| quorum/ingestion/adapter.py (NEW) | ingestion/trading_agents_adapter.py |
| quorum/domain/credibility.py (NEW) | orchestration/agents/credibility.py |
| quorum/domain/contradictions.py (NEW) | orchestration/analysis/contradictions.py |
| quorum/domain/rating.py (NEW) | orchestration/agents/utils/rating.py |
| quorum/agents/schemas.py | orchestration/agents/schemas.py, utils/structured.py |
| quorum/services/memory_service.py | orchestration/memory/outcomes.py, config.py benchmark_for |
| quorum/domain/risk.py (NEW) | models/risk_assessment.py (pure math only) |
| quorum/evals/backtest.py (NEW) | orchestration/backtesting.py |

Golden tests to port/adapt:
  tests/test_social_ingestion_unit.py
  tests/test_trading_agents_adapter.py
  tests/test_credibility_unit.py
  tests/test_contradictions_unit.py
  tests/test_rating_unit.py
  tests/test_memory_unit.py
  tests/test_ingestion_unit.py

---

## PHASE A — LIVE SOCIAL INGESTION (Priority 1)

### Goal
Replace quorum/ingestion/social.py stub with real Reddit + StockTwits public APIs.

### Salvage
- ingestion/social/reddit.py — fetch_reddit_posts (public JSON, no API key, 429 handling)
- ingestion/social/stocktwits.py — fetch_stocktwits_messages (public symbol stream)

### Quorum requirements
- Implement async httpx versions matching Source interface (fetch → SourceResult)
- Each post → SourceItem with source_ref, span, content, metadata (platform, sentiment, url, created_at)
- Respect ingestion_stub_enabled() — stub when QUORUM_INGESTION_STUB=1 or network failure
- Wire social through ALL paths:
  - quorum/services/ingestion_service.py _default_orchestrator()
  - quorum/workers/tasks.py _build_orchestrator() — currently omits social; FIX
  - quorum/api/v1/ingestion.py IngestionSourceName — add "social"
- Persist to social_posts table via existing ingestion_service path
- Sentiment analyst node must receive real social evidence when stub off

### Acceptance
- tests/test_ingestion.py extended with mocked HTTP fixtures for Reddit + StockTwits
- Social items appear in evidence table with source_type="social", stub=false in live mode
- Worker and API ingestion runs include social when requested

---

## PHASE B — NEWS BREADTH (Priority 2)

### Goal
Expand quorum/ingestion/news.py beyond single Yahoo RSS headline feed.

### Salvage
- ingestion/news_aggregator.py — NewsData.io, NewsAPI, Reuters/AP/Yahoo RSS fallbacks

### Quorum requirements
- Async multi-source fetch with ordered fallback (try NewsAPI → NewsData → RSS bundle)
- Env vars: NEWS_API_KEY, NEWSDATA_API_KEY (document in .env.example)
- Apply since filter correctly — currently accepted but not enforced in news.py
- Dedupe by URL/title; cap at _MAX_ITEMS per ticker
- SourceItem metadata: outlet, published_at, url, source_provider
- Major outlet domains get higher authority metadata (feeds credibility phase)

### Acceptance
- Unit tests with httpx mock for each provider + fallback chain
- since= datetime filters articles correctly
- Graceful degradation: one provider down → next provider used

---

## PHASE C — SEC DEPTH (Priority 3)

### Goal
Move from filing metadata + synthetic snippet to real filing content spans.

### Salvage
- ingestion/sec_filings_scraper.py — get_company_facts, filing body fetch, paragraph parsing

### Quorum requirements
- Keep existing CIK resolution + submissions flow in quorum/ingestion/sec.py
- Add: fetch filing document text (10-K Item 7, 10-Q MD&A, 8-K items) when available
- SourceItem.span must be citation-grade: "10-K FY2024 · Item 7 · paragraph 3" not just accession
- Large bodies: optionally store full text in R2 (quorum/infra/storage.py), evidence.content = excerpt + storage_key in metadata
- Respect SEC User-Agent requirement; rate limit via existing rate_limit.py
- since filter on filing_date

### Acceptance
- Tests with mocked SEC JSON + sample HTML filing fixture
- Evidence rows have non-stub spans when live
- No regression on existing SEC metadata path

---

## PHASE D — YAHOO / TECHNICAL ADAPTER RICHNESS (Priority 4)

### Goal
Unify market data for technical analyst: OHLCV, indicators, company info.

### Salvage
- ingestion/yahoo_finance_api.py — historical data, indicators
- ingestion/trading_agents_adapter.py — _df_to_ohlcv_records, _simple_price_indicators (RSI, SMA), get_technical_data, get_fundamentals_data, cached_fetch pattern, _json_safe

### Quorum requirements
- Create quorum/ingestion/adapter.py — thin async layer over existing Source implementations
  - get_fundamentals_data(ticker) → JSON-safe dict from SEC + Yahoo evidence
  - get_technical_data(ticker, date) → OHLCV records + RSI(14) + SMA(20/50)
  - get_news_data(ticker) → normalized headlines
  - get_sentiment_data(ticker) → social + headline tone summary
- Redis-backed TTL cache (reuse quorum/ingestion/cache.py), not in-memory only
- Extend quorum/ingestion/yahoo.py OR adapter to populate price_series table consistently
  (fix: Yahoo SourceItem must include date in metadata for price_series routing)
- technical_analyst_node reads from adapter shapes, emits claims with evidence_ids
- yfinance: required in prod when QUORUM_INGESTION_STUB=0 — add to preflight_production.py

### Acceptance
- Port test_trading_agents_adapter.py golden shapes
- Technical analyst claims reference price/evidence rows, not free-floating numbers
- Adapter returns JSON-serializable structures (no numpy/pandas leakage to API)

---

## PHASE E — CREDIBILITY + CONTRADICTIONS (Priority 5 — BIGGEST PRODUCT GAP)

### Goal
Make Trust panel and PM conviction calibration evidence-aware, stub-safe, no LLM required.

### Salvage
- orchestration/agents/credibility.py — score_sources, aggregate_credibility
  Dimensions: authority, recency, corroboration, bias → weighted credibility + label
  Source hierarchy: SEC > major news > generic news > social
- orchestration/analysis/contradictions.py — find_contradictions, confidence_band
  Compare bull vs bear theses + analyst report tones → {topic, side_a, side_b, severity}
  Derive confidence_band: "high" | "medium" | "low"

### Quorum requirements
- Pure functions in quorum/domain/credibility.py and quorum/domain/contradictions.py
  (no SQL, no HTTP — input: evidence metadata + agent state dicts)
- Wire into graph AFTER analysts, BEFORE debate:
  - Score all evidence items used so far → store in AgentState (credibility_scores: dict[str, float])
  - After debate + risk → run contradiction detector → AgentState (contradictions, confidence_band)
- PM node (quorum/agents/nodes/portfolio_manager.py):
  - Inject credibility summary + contradictions + confidence_band into prompt
  - Lower conviction when confidence_band="low" or high-severity contradictions exist
- Persist to analysis_runs metadata or new columns via Alembic if needed
- API: expose credibility + contradictions on GET /analysis/runs/{id}
- Frontend:
  - frontend/components/trust-panel.tsx — show credibility badge per evidence source
  - War Room — show confidence_band meter during PM step
  - Surface stub flag on evidence (EvidenceItemResponse currently omits metadata.stub)

### Acceptance
- Port test_credibility_unit.py and test_contradictions_unit.py verbatim logic
- Stub-safe: full result with zero LLM keys
- SEC evidence scores higher than social in unit tests
- Bull/bear opposing theses → at least one contradiction detected

---

## PHASE F — RATING / SCHEMA UTILITIES (Priority 6)

### Goal
Structured, deterministic parsing shared by trader and PM nodes.

### Salvage
- orchestration/agents/utils/rating.py — RATINGS_5_TIER, parse_rating
- orchestration/agents/schemas.py — ResearchPlan, TraderProposal, PMDecision shapes
- orchestration/agents/utils/structured.py — invoke_structured patterns (adapt to quorum/agents/llm_gateway.py)

### Quorum requirements
- quorum/domain/rating.py — dependency-free parse_rating + RATINGS_5_TIER
- Extend quorum/agents/schemas.py with TraderProposal, PMDecision Pydantic models
- PM final decision uses parse_rating as fallback when structured output missing rating
- Map 5-tier rating → action (Buy/Overweight → buy, Sell/Underweight → sell, Hold → hold)
- decision row stores both action and rating tier

### Acceptance
- Port test_rating_unit.py
- PM node never returns unparseable action strings to memory_service

---

## PHASE G — BENCHMARK-AWARE OUTCOMES (Priority 7)

### Goal
Replace hardcoded SPY benchmark with international suffix-aware routing.

### Salvage
- config.py TradingAgentsConfig.benchmark_for(ticker) — .T→^N225, .L→^FTSE, .HK→^HSI, .DE→^GDAXI, default→SPY
- orchestration/memory/outcomes.py — fetch_forward_return, fetch_alpha (close-to-close, fail-soft)

### Quorum requirements
- quorum/domain/benchmarks.py (NEW) — benchmark_for(ticker: str) -> str
- quorum/services/memory_service.py — use benchmark_for(decision.ticker) instead of BENCHMARK_SYMBOL constant
- Align outcome math with outcomes.py: close-to-close, trading-day offsets, alpha = realized - benchmark
- Store benchmark symbol on outcomes row (Alembic migration if column missing)
- Config: DEFAULT_BENCHMARK=SPY in quorum/config.py

### Acceptance
- Unit tests: AAPL→SPY, 7203.T→^N225, VOD.L→^FTSE
- memory_service outcome job uses correct benchmark per ticker
- Fail-soft when benchmark prices unavailable (existing stub path preserved)

---

## PHASE H — RISK MATH + BACKTEST FOR EVALS (Priority 8 — Optional / Phase 7)

### Goal
Pure quant functions for technical analyst enrichment + CI eval harness. NOT a robo-advisor.

### Salvage (strip plotting/deps)
- models/risk_assessment.py — extract pure functions only:
  calculate_var, calculate_sharpe_ratio, calculate_sortino_ratio, calculate_beta,
  calculate_maximum_drawdown, comprehensive_risk_analysis
- orchestration/backtesting.py — _forward_returns, _action_was_correct, run_single_backtest pattern

### Quorum requirements
- quorum/domain/risk.py — numpy/pandas OK, NO matplotlib/seaborn imports
- technical_analyst_node optionally enriches report with risk metrics when OHLCV available
- quorum/evals/backtest.py — run historical analysis stubs, compare action vs forward return
  Uses existing evals/harness.py; add metric: decision_accuracy_5d
- Backtest does NOT hit live LLM in CI — stub graph only
- Document in quorum/evals/ — not exposed as customer-facing API

### Acceptance
- tests/test_risk_domain.py — VaR/Sharpe on fixed price series fixture
- tests/test_eval_backtest.py — _action_was_correct matrix (BUY/SELL/HOLD)
- eval harness runs in CI without network

---

## CROSS-CUTTING FIXES (do during above phases)

1. Worker vs service orchestrator parity — same DEFAULT_SOURCES everywhere
2. Evidence embeddings: after ingest, call embedding_service.embed_text on evidence.content
   (column exists, never populated) — add ivfflat index via Alembic if embedding volume warrants
3. API EvidenceItemResponse — include stub: bool and credibility_score when available
4. .env.example — document NEWS_API_KEY, NEWSDATA_API_KEY, SEC contact email
5. scripts/preflight_production.py — assert social/news keys or explicit stub mode

---

## IMPLEMENTATION ORDER (strict)

```
A Social live
  → B News breadth
    → C SEC depth
      → D Yahoo/adapter
        → E Credibility + contradictions  ← demo wow moment
          → F Rating/schemas
            → G Benchmark outcomes
              → H Risk math + eval backtest (optional)
```

Do NOT start Phase E until Phases A–D provide real evidence metadata for credibility to score.

---

## DEFINITION OF DONE (whole salvage)

- [ ] All 8 phases complete OR explicitly deferred with user approval
- [ ] pytest tests/ green; new unit tests for every salvaged module
- [ ] No Flask/code from reference repo copied wholesale
- [ ] Trust panel shows credibility; War Room shows confidence_band
- [ ] Social ingestion live when stub off; worker includes social
- [ ] PM conviction reflects contradictions (lower when bear/bull conflict severe)
- [ ] Outcomes use per-ticker benchmark, not hardcoded SPY only
- [ ] .env.example updated; no secrets committed
- [ ] Summarize each phase: files changed, tests added, follow-up risks

## START

1. Read quorum/ingestion/social.py and financial-data-ingestion/ingestion/social/*.py
2. Implement Phase A
3. Run pytest tests/test_ingestion.py -v
4. Report summary and proceed to Phase B unless blocked
```

---

## Phase tracker

| Phase | Name | Status | Notes |
|-------|------|--------|-------|
| A | Live social ingestion | ✅ Done | Reddit + StockTwits; worker + API |
| B | News breadth | ✅ Done | NewsAPI → NewsData → RSS fallback |
| C | SEC depth | ✅ Done | Citation-grade filing spans, optional R2 |
| D | Yahoo / technical adapter | ✅ Done | OHLCV, RSI/SMA, adapter.py |
| E | Credibility + contradictions | ✅ Done | Trust panel, confidence band, PM calibration |
| F | Rating / schema utilities | ✅ Done | domain/rating.py (parse_rating, rating_to_action); TraderProposal/PMDecision schemas; PM node recovers valid rating. rating_tier DB column deferred |
| G | Benchmark-aware outcomes | ✅ Done | domain/benchmarks.py benchmark_for(ticker); memory_service per-ticker benchmark; outcomes.benchmark_symbol column (migration 009) |
| H | Risk math + eval backtest | ✅ Done | domain/risk.py (VaR/Sharpe/Sortino/beta/drawdown); evals/backtest.py decision_accuracy_5d; analysts.py enrichment deferred |

Update the Status column as work progresses: ⬜ Not started · 🟡 In progress · ✅ Done · ⏸ Deferred

---

## Related docs

- [MASTER_PROMPT.md](../MASTER_PROMPT.md) — product spec and architecture
- [REFERENCE_PROJECTS.md](./REFERENCE_PROJECTS.md) — salvage source inventory
- [reference/TRADINGAGENTS_INTEGRATION.md](./reference/TRADINGAGENTS_INTEGRATION.md) — agent integration spec
- [.cursor/skills/quorum-salvage/SKILL.md](../.cursor/skills/quorum-salvage/SKILL.md) — file-by-file port map
