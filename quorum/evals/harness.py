"""Run eval suite against golden fixtures."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorum.evals.backtest import BACKTEST_METRIC_REGISTRY
from quorum.evals.metrics import METRIC_REGISTRY

logger = logging.getLogger(__name__)

_GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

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


def discover_fixtures(golden_dir: Path | None = None) -> list[Path]:
    """Return sorted JSON fixture paths from the golden directory."""
    root = golden_dir or _GOLDEN_DIR
    if not root.is_dir():
        return []
    return sorted(root.glob("*.json"))


def run_eval_suite(golden_dir: Path | None = None) -> EvalReport:
    """Load all golden fixtures and score them."""
    report = EvalReport()
    for path in discover_fixtures(golden_dir):
        fixture = _load_fixture(path)
        fixture_id = str(fixture.get("eval_id") or path.stem)
        report.results.extend(score_fixture(fixture, fixture_id=fixture_id))
    return report
