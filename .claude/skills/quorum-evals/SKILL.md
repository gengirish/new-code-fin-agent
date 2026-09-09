---
name: quorum-evals
description: CI eval harness for Quorum agent output quality and backtested decision accuracy. Use when writing golden datasets, scoring agent claims, or gating CI on eval regression.
---

# Quorum Eval Harness

## CI gate

Eval score regression **fails CI** — same bar as unit tests.

## Eval types

1. **Agent quality** — claim faithfulness to evidence, citation coverage, debate coherence
2. **Decision accuracy** — backtested `was_correct` on golden decisions
3. **Structured output** — Pydantic schema compliance per node

## Layout

```
evals/
├── datasets/
│   ├── golden_runs.jsonl      # ticker, date, expected claim themes
│   └── financebench_sample/   # from literature-review-framework
├── scorers/
│   ├── faithfulness.py
│   ├── citation_coverage.py
│   └── decision_accuracy.py
├── run_evals.py
└── conftest.py
```

## Example scorer

```python
def score_citation_coverage(run: AnalysisRun) -> float:
    claims = run.claims
    if not claims:
        return 0.0
    cited = sum(1 for c in claims if c.evidence_ids)
    return cited / len(claims)
```

## Golden run fixture

Use historical tickers with known outcomes — avoid temporal leakage (see FinAgentEval proposal).

## References

- `literature-review-framework/.../MTech_Thesis_Proposal_FinAgentEval.md`
- `literature-review-framework/benchmarks/financebench/`
- `financial-data-ingestion` test patterns

## LangSmith

Export eval traces for debugging agent regressions. Tag runs with `eval_id` + git SHA.

## pytest integration

```bash
pytest evals/ -m eval --tb=short
```

Mark eval tests `@pytest.mark.eval` — run in dedicated CI job after unit tests.
