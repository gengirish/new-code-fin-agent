"""Phase III evaluation harness — offline, reproducible experiment runner.

Eval-only tooling for the M.Tech Phase III report (`docs/phase3/`). Nothing here
is imported by the product: it builds ablated variants of the production
analysis graph, runs them over a fixed ticker panel, and emits raw JSONL plus
LaTeX table fragments under `docs/phase3/evidence/`.

Two honesty rules this package enforces mechanically:

* Every emitted record carries ``llm_mode`` (``stub`` or ``live``),
  ``evidence_source`` (``synthetic`` or ``ingested``) and ``price_source``
  (``synthetic`` or ``historical``). Stub/synthetic runs exercise the pipeline,
  not model quality, and must be labeled as such in the report.
* Ablation arms are built here, not by editing production code, so
  ``quorum/agents/graph.py`` stays the single description of the shipped system.
"""

from __future__ import annotations

__all__ = ["arms", "panel", "report_tables"]
