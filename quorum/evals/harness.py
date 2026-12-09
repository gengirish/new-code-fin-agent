"""Run the eval suite: stub-graph output scored against golden panels."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorum.evals.backtest import (
    BACKTEST_METRIC_REGISTRY,
    backtest_from_output,
    decision_accuracy_5d,
)
from quorum.evals.metrics import METRIC_REGISTRY
from quorum.evals.stub_graph import run_stub_panel

logger = logging.getLogger(__name__)

_GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

# Data files that live beside the panels but are not eval panels.
_NON_PANEL_FILES = frozenset({"track_record_universe.json"})

# Additive scorer lookup: base agent-output metrics plus the CI backtest
# metric(s). Backtest metrics are only ever applied when a fixture requests
# them explicitly (see `_resolve_metrics`), so existing fixtures are untouched.
_SCORERS = {**METRIC_REGISTRY, **BACKTEST_METRIC_REGISTRY}


@dataclass
class EvalResult:
    """Outcome for one metric on one golden fixture."""

    fixture_id: str
    metric: str
    passed: bool
    message: str = ""


@dataclass
class EvalReport:
    """Aggregated eval run summary."""

    results: list[EvalResult] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> int:
        return sum(1 for result in self.results if not result.passed)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def ok(self) -> bool:
        return self.failed == 0


def _load_fixture(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _resolve_metrics(fixture: dict[str, Any]) -> list[str]:
    requested = fixture.get("metrics")
    if isinstance(requested, list) and requested:
        return [str(name) for name in requested]
    return list(METRIC_REGISTRY)


def score_fixture(fixture: dict[str, Any], *, fixture_id: str) -> list[EvalResult]:
    """Score one golden fixture output against its configured metrics."""
    output = fixture.get("output")
    if not isinstance(output, dict):
        return [
            EvalResult(
                fixture_id=fixture_id,
                metric="fixture",
                passed=False,
                message="fixture missing 'output' object",
            )
        ]

    results: list[EvalResult] = []
    for metric_name in _resolve_metrics(fixture):
        scorer = _SCORERS.get(metric_name)
        if scorer is None:
            results.append(
                EvalResult(
                    fixture_id=fixture_id,
                    metric=metric_name,
                    passed=False,
                    message=f"unknown metric: {metric_name}",
                )
            )
            continue
        try:
            passed = bool(scorer(output))
        except Exception as exc:
            logger.exception("metric %s failed on %s", metric_name, fixture_id)
            results.append(
                EvalResult(
                    fixture_id=fixture_id,
                    metric=metric_name,
                    passed=False,
                    message=str(exc),
                )
            )
            continue
        results.append(
            EvalResult(
                fixture_id=fixture_id,
                metric=metric_name,
                passed=passed,
                message="" if passed else f"{metric_name} check failed",
            )
        )
    return results


def score_panel(fixture: dict[str, Any], *, fixture_id: str) -> list[EvalResult]:
    """Run the stub graph over a panel fixture and score what it actually produced."""
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        return [
            EvalResult(
                fixture_id=fixture_id,
                metric="fixture",
                passed=False,
                message="fixture missing 'cases' list",
            )
        ]

    outputs = run_stub_panel(cases, trade_date=str(fixture.get("trade_date") or ""))
    results: list[EvalResult] = []
    for output in outputs:
        results.extend(
            score_fixture(
                {"metrics": fixture.get("metrics"), "output": output},
                fixture_id=f"{fixture_id}:{output['ticker']}",
            )
        )
    results.extend(_score_accuracy(fixture, outputs, fixture_id=fixture_id))
    return results


def _score_accuracy(
    fixture: dict[str, Any],
    outputs: list[dict[str, Any]],
    *,
    fixture_id: str,
) -> list[EvalResult]:
    """Gate the panel on 5d accuracy, and on every case being scoreable at all.

    ``decision_accuracy_5d`` leaves undecidable cases out of its denominator, so
    the floor alone would miss a pipeline that stops producing a usable action.
    Stub ratings are a hash of the ticker, so this guards the rating -> action ->
    outcome path and is not a measure of predictive skill.
    """
    decided = [o for o in outputs if backtest_from_output(o)["was_correct"] is not None]
    results = [
        EvalResult(
            fixture_id=fixture_id,
            metric="backtest_decidable",
            passed=len(decided) == len(outputs),
            message=f"{len(decided)}/{len(outputs)} cases decidable",
        )
    ]
    floor = fixture.get("min_decision_accuracy_5d")
    if not isinstance(floor, int | float):
        results.append(
            EvalResult(
                fixture_id=fixture_id,
                metric="decision_accuracy_5d",
                passed=False,
                message="fixture missing 'min_decision_accuracy_5d'",
            )
        )
        return results
    accuracy = decision_accuracy_5d(outputs)
    results.append(
        EvalResult(
            fixture_id=fixture_id,
            metric="decision_accuracy_5d",
            passed=accuracy >= floor,
            message=f"{accuracy:.2f}, floor {floor:.2f} (stub pipeline check, not skill)",
        )
    )
    return results


def discover_fixtures(golden_dir: Path | None = None) -> list[Path]:
    """Return sorted JSON fixture paths from the golden directory."""
    root = golden_dir or _GOLDEN_DIR
    if not root.is_dir():
        return []
    return sorted(p for p in root.glob("*.json") if p.name not in _NON_PANEL_FILES)


def run_eval_suite(golden_dir: Path | None = None) -> EvalReport:
    """Load all golden panels, run the stub graph over them, and score the output."""
    report = EvalReport()
    for path in discover_fixtures(golden_dir):
        fixture = _load_fixture(path)
        fixture_id = str(fixture.get("eval_id") or path.stem)
        report.results.extend(score_panel(fixture, fixture_id=fixture_id))
    return report
