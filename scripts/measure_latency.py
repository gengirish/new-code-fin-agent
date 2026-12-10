#!/usr/bin/env python3
"""Measure cold vs warm latency per endpoint against a running API (QA D8).

"Cold" is the first request to each endpoint after the API process starts (start
the API fresh before running); "warm" is the median of the next N requests. Also
reports, per page, the sum of its endpoints (serial waterfall) against the
slowest one (what the page costs if its fetches run in parallel).

Read-only GETs. Refuses non-local base URLs unless --allow-remote is given (and
only ever issues GETs, so a remote run is still read-only).

    python scripts/measure_latency.py --base-url http://127.0.0.1:8765 \\
        --fixture fixture.json [--warm 5] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from urllib.parse import urlparse

import httpx

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def endpoints(fx: dict, decision_id: str | None) -> list[tuple[str, str, str]]:
    done, held = fx["completed_run_id"], fx["awaiting_run_id"]
    rows = [
        ("Overview", "health (deep)", "/api/v1/health"),
        ("Overview", "health (live)", "/api/v1/health/live"),
        ("All pages", "auth/me", "/api/v1/auth/me"),
        ("War Room", "runs list", "/api/v1/analysis/runs?limit=20&include_failed=false"),
        ("War Room", "alerts", "/api/v1/watchlists/alerts"),
        ("Run page", "run", f"/api/v1/analysis/runs/{done}"),
        ("Run page", "claims", f"/api/v1/analysis/runs/{done}/claims"),
        ("Run page", "timeline", f"/api/v1/analysis/runs/{done}/timeline"),
        ("HITL review", "run", f"/api/v1/analysis/runs/{held}"),
        ("HITL review", "interrupt", f"/api/v1/analysis/runs/{held}/interrupt"),
        ("Journal", "decisions", "/api/v1/journal/decisions"),
        ("Journal", "calibration", "/api/v1/journal/calibration"),
        ("Settings", "billing usage", "/api/v1/billing/usage"),
        ("Settings", "audit log", "/api/v1/admin/audit-log?limit=25"),
        ("Watchlists", "watchlists", "/api/v1/watchlists"),
    ]
    if decision_id:
        rows.append(("Decision detail", "decision", f"/api/v1/journal/decisions/{decision_id}"))
    return rows


def timed(client: httpx.Client, path: str) -> tuple[float, int]:
    start = time.perf_counter()
    resp = client.get(path)
    return (time.perf_counter() - start) * 1000, resp.status_code


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--warm", type=int, default=5)
    ap.add_argument("--json")
    ap.add_argument("--allow-remote", action="store_true")
    args = ap.parse_args()

    if urlparse(args.base_url).hostname not in LOCAL_HOSTS and not args.allow_remote:
        sys.exit("refusing a non-local base URL without --allow-remote")

    with open(args.fixture) as fh:
        fx = json.load(fh)
    headers = {"Authorization": f"Bearer {fx['token']}"}
    with httpx.Client(base_url=args.base_url, headers=headers, timeout=60) as client:
        # Learn a decision id without warming the decisions endpoint's own path twice:
        # this call is the decisions list's cold sample.
        cold_list_ms, status = timed(client, "/api/v1/journal/decisions")
        items = client.get("/api/v1/journal/decisions").json()
        items = items.get("items", items) if isinstance(items, dict) else items
        first = items[0] if items else None
        decision_id = (first.get("id") or first.get("decision", {}).get("id")) if first else None

        results = []
        for page, name, path in endpoints(fx, decision_id):
            if path == "/api/v1/journal/decisions":
                cold, code = cold_list_ms, status
            else:
                cold, code = timed(client, path)
            warm = [timed(client, path)[0] for _ in range(args.warm)]
            results.append(
                {
                    "page": page,
                    "endpoint": name,
                    "path": path,
                    "status": code,
                    "cold_ms": round(cold, 1),
                    "warm_ms": round(statistics.median(warm), 1),
                }
            )

    print("| Page | Endpoint | Status | Cold (ms) | Warm median (ms) |")
    print("|---|---|---|---|---|")
    for r in results:
        cells = (r["page"], r["endpoint"], r["status"], r["cold_ms"], r["warm_ms"])
        print("| " + " | ".join(str(c) for c in cells) + " |")

    print("\n| Page | Serial sum, warm (ms) | Parallel (slowest), warm (ms) |")
    print("|---|---|---|")
    auth = next(r["warm_ms"] for r in results if r["endpoint"] == "auth/me")
    for page in dict.fromkeys(r["page"] for r in results):
        if page == "All pages":
            continue
        rows = [r["warm_ms"] for r in results if r["page"] == page]
        print(f"| {page} | {round(auth + sum(rows), 1)} | {round(max([auth, *rows]), 1)} |")

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(results, fh, indent=2)


if __name__ == "__main__":
    main()
