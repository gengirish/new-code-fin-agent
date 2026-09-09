---
name: quorum-flywheel
description: Decision-to-outcome memory flywheel for Quorum — scheduled outcome measurement, lesson generation, calibration metrics, and pgvector retrieval into PM prompts. Use when building outcomes jobs, Decision Journal API, or fundraising metrics.
---

# Quorum Flywheel (Decision → Outcome → Lesson)

## Tables

```python
Decision(run_id, ticker, action, conviction, thesis_summary, decided_at)
Outcome(decision_id, horizon, realized_return, benchmark_return, was_correct, measured_at)
Lesson(org_id, decision_id, text, embedding)
```

## Scheduled worker

Run daily (Arq cron):

```python
async def measure_outcomes(ctx):
    pending = await decision_repo.pending_outcomes(horizons=["1w", "1m", "3m"])
    for decision in pending:
        realized = await market_service.return_since(decision.ticker, decision.decided_at, horizon)
        benchmark = await market_service.spy_return_same_period(...)
        was_correct = evaluate(decision.action, realized, benchmark)
        outcome = Outcome(...)
        lesson_text = await reflection_llm(decision, outcome)
        lesson = Lesson(embedding=embed(lesson_text), ...)
```

## Reflection prompt

Feed decision thesis + debate summary + actual outcome → concise lesson for future PM context.

## PM retrieval

Before `portfolio_manager` node:

```python
similar = await lesson_repo.search(org_id, query_embedding, k=5)
state["lessons_context"] = [l.text for l in similar]
```

## Decision Journal API

```
GET /api/v1/journal/decisions?org_id=&page=
GET /api/v1/journal/calibration  → { hit_rate, by_horizon, rolling_30d }
```

## Fundraising metrics

Instrument from day one:
- Time-to-thesis (activation)
- Rolling calibration (flywheel proof)
- % theses marked "shipped to IC"
- Cost per analysis trending down

## Salvage

- `financial-data-ingestion/orchestration/memory/outcomes.py`
- `financial-data-ingestion/orchestration/reflection.py`
- `TradingAgents/tradingagents/graph/reflection.py`

## Eval

Golden dataset: known decisions + market data → assert `was_correct` logic. Gate CI.
