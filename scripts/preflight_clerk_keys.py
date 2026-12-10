#!/usr/bin/env python3
"""Pre-deploy check: fail if any Clerk value points at a development instance (QA D15).

Reads the current environment, or KEY=VALUE env files given as arguments (for example
the output of ``vercel env pull`` for a *preview* environment, or a local .env). Prints
variable names and reasons only, never the values. Exit 1 if a dev key is found.

    python scripts/preflight_clerk_keys.py                 # current environment
    python scripts/preflight_clerk_keys.py .env frontend/.env.local

Read-only: it changes no environment, on Fly, Vercel or anywhere else. The API itself
only *warns* on startup (quorum/infra/production.py); this script is the hard gate.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quorum.infra.clerk_keys import clerk_dev_findings  # noqa: E402


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        values[key.strip()] = value.strip().strip("'\"")
    return values


def main(argv: list[str]) -> int:
    sources: list[tuple[str, dict[str, str]]] = (
        [(arg, parse_env_file(Path(arg))) for arg in argv]
        if argv
        else [("environment", dict(os.environ))]
    )
    failed = False
    for label, env in sources:
        findings = clerk_dev_findings(env)
        for finding in findings:
            print(f"FAIL {label}: {finding}")
        failed = failed or bool(findings)
        if not findings:
            print(f"ok   {label}: no Clerk development keys")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
