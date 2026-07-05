"""CLI entry: python -m quorum.evals.run_evals"""

from __future__ import annotations

import sys

from quorum.evals.harness import run_eval_suite


def main() -> int:
    report = run_eval_suite()
    if report.total == 0:
        print("No golden fixtures found — nothing to evaluate.")
        return 1

    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        detail = f" ({result.message})" if result.message else ""
        print(f"[{status}] {result.fixture_id} :: {result.metric}{detail}")

    print(f"\nSummary: {report.passed}/{report.total} passed, {report.failed} failed")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
