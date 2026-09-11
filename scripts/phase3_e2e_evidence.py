#!/usr/bin/env python3
"""Turn Playwright JSON reports into the Phase III end-to-end evidence table.

Nothing in ``docs/phase3/evidence`` is hand-written. This script is the only
producer of ``tab_e2e.tex`` and ``e2e_summary.json``; it reads the raw reporter
output emitted by::

    cd frontend
    CI=true PLAYWRIGHT_JSON_OUTPUT_NAME=<abs path>/local-smoke.json \\
        npx playwright test --config=e2e/playwright.config.ts \\
        --reporter=list,json <smoke specs>

and the equivalent for the journey and deployed suites. ``CI=true`` matters: it
switches the harness onto a production build (``next build && next start``),
which is what the CI workflow runs and the only configuration whose timings are
comparable. Under ``next dev`` a cold compile of a dynamic route can exceed the
15 s expect timeout and fail assertions for reasons that have nothing to do with
the system under test.

Usage:
    python scripts/phase3_e2e_evidence.py
    python scripts/phase3_e2e_evidence.py --reports docs/phase3/evidence/e2e
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_EVIDENCE_DIR = _REPO_ROOT / "docs" / "phase3" / "evidence"
_REPORT_DIR = _EVIDENCE_DIR / "e2e"

# Report filename -> (row label, what the suite covers) in table order.
SUITES: dict[str, tuple[str, str]] = {
    "local-smoke.json": ("Smoke (local)", "marketing, navigation, compliance, settings, RBAC"),
    "local-journey.json": (
        "Journey (local)",
        "run $\\rightarrow$ debate $\\rightarrow$ provenance $\\rightarrow$ report",
    ),
    "deployed-smoke.json": ("Smoke (deployed)", "production Vercel frontend + Fly API"),
}


@dataclass
class SuiteResult:
    """One Playwright report, flattened to the numbers the table prints."""

    label: str
    coverage: str
    passed: int = 0
    failed: int = 0
    flaky: int = 0
    skipped: int = 0
    duration_s: float = 0.0
    started: str = ""
    failures: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.flaky + self.skipped

    @property
    def pass_rate(self) -> float:
        denominator = self.passed + self.failed + self.flaky
        if denominator == 0:
            return 0.0
        return 100.0 * (self.passed + self.flaky) / denominator


def _walk_specs(suite: dict, out: list[tuple[str, str, list[dict]]]) -> None:
    """Collect (file, title, results) for every test, recursing into sub-suites."""
    for spec in suite.get("specs", []):
        for test in spec.get("tests", []):
            out.append((suite.get("file", "?"), spec.get("title", "?"), test.get("results", [])))
    for child in suite.get("suites", []):
        _walk_specs(child, out)


def load_report(path: Path, label: str, coverage: str) -> SuiteResult:
    report = json.loads(path.read_text(encoding="utf-8"))
    stats = report.get("stats", {})
    result = SuiteResult(
        label=label,
        coverage=coverage,
        skipped=int(stats.get("skipped", 0)),
        duration_s=float(stats.get("duration", 0.0)) / 1000.0,
        started=str(stats.get("startTime", "")),
    )

    specs: list[tuple[str, str, list[dict]]] = []
    for suite in report.get("suites", []):
        _walk_specs(suite, specs)

    for file, title, results in specs:
        if not results:
            continue
        last = results[-1]["status"]
        if last == "passed":
            # A test that only went green on retry is reported as flaky, not as
            # a clean pass: the first-attempt failure is a real observation.
            if len(results) > 1:
                result.flaky += 1
            else:
                result.passed += 1
        elif last == "skipped":
            continue  # already counted from stats
        else:
            result.failed += 1
            result.failures.append(f"{file} :: {title} [{last}]")
    return result


def _tex_escape(value: str) -> str:
    return value.replace("_", "\\_").replace("%", "\\%").replace("&", "\\&")


def render_table(results: list[SuiteResult]) -> str:
    rows = []
    for r in results:
        rows.append(
            f"        {_tex_escape(r.label)} & {r.coverage} & {r.total} & "
            f"{r.passed} & {r.flaky} & {r.failed} & {r.pass_rate:.1f} & "
            f"{r.duration_s / 60.0:.1f} \\\\"
        )
    body = "\n".join(rows)
    return f"""\\begin{{table}}[h!]
    \\centering
    \\caption{{End-to-end functional verification. Every suite drives a real browser
    against the running API, worker, Postgres and Redis; no component is mocked.
    A test that passed only on retry is counted as flaky, not as a pass.}}
    \\label{{tab:e2e}}
    \\small
    \\setlength{{\\tabcolsep}}{{4pt}}
    \\begin{{tabularx}}{{\\textwidth}}{{@{{}}l>{{\\raggedright\\arraybackslash}}Xcccccc@{{}}}}
        \\toprule
        \\textbf{{Suite}} & \\textbf{{Covers}} & \\textbf{{Tests}} & \\textbf{{Pass}} &
        \\textbf{{Flaky}} & \\textbf{{Fail}} & \\textbf{{Rate (\\%)}} & \\textbf{{Wall (min)}} \\\\
        \\midrule
{body}
        \\bottomrule
    \\end{{tabularx}}
\\end{{table}}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reports",
        type=Path,
        default=_REPORT_DIR,
        help="directory holding the Playwright JSON reports",
    )
    parser.add_argument("--out", type=Path, default=_EVIDENCE_DIR)
    args = parser.parse_args()

    results: list[SuiteResult] = []
    for filename, (label, coverage) in SUITES.items():
        path = args.reports / filename
        if not path.exists():
            print(f"skip (absent): {path}")
            continue
        results.append(load_report(path, label, coverage))

    if not results:
        raise SystemExit(f"no Playwright reports found under {args.reports}")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "tab_e2e.tex").write_text(render_table(results), encoding="utf-8")

    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "suites": [
            {
                "label": r.label,
                "started": r.started,
                "total": r.total,
                "passed": r.passed,
                "flaky": r.flaky,
                "failed": r.failed,
                "skipped": r.skipped,
                "pass_rate_pct": round(r.pass_rate, 1),
                "duration_s": round(r.duration_s, 1),
                "failures": r.failures,
            }
            for r in results
        ],
    }
    (args.out / "e2e_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    for r in results:
        print(
            f"{r.label:<18} {r.total:>3} tests  "
            f"{r.passed} pass / {r.flaky} flaky / {r.failed} fail  "
            f"({r.pass_rate:.1f}%, {r.duration_s / 60.0:.1f} min)"
        )
        for failure in r.failures:
            print(f"    FAIL {failure}")
    print(f"\nwrote {args.out / 'tab_e2e.tex'}")
    print(f"wrote {args.out / 'e2e_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
