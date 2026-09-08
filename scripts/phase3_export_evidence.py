#!/usr/bin/env python
"""Export real ingested evidence for the Phase III panel, without touching a database.

The production ingestion path persists evidence through a repository under RLS, and its
orchestrator wraps every fetch in a Redis-backed cache and rate limiter. For the
evaluation we only need the evidence *content*, so this script calls the same four
shipped source adapters directly and writes their normalized ``SourceItem`` output to
``docs/phase3/data/evidence/<TICKER>.json``.

Bypassing the orchestrator avoids both a Postgres and a Redis dependency in an offline
eval harness. The evidence itself is still produced by the shipped adapters and is not
re-implemented here; only the cache, rate limiter and retry wrapper are skipped, and a
simple sequential retry replaces the last of those.

    python scripts/phase3_export_evidence.py --trade-date 2026-06-01

Then re-run the experiments against it:

    python scripts/phase3_experiments.py --live --evidence-dir docs/phase3/data/evidence

Credentials: Yahoo Finance, SEC EDGAR and Reddit need only a User-Agent. The news adapter
needs NEWS_API_KEY or NEWSDATA_API_KEY; without one it yields no items and the run is
recorded as covering three source types rather than four.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.phase3_harness import panel as panel_mod  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "data" / "evidence"
SOURCE_TYPES = ["yahoo_finance", "sec_edgar", "news", "social"]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, help="Panel JSON (default: built-in 20 names)")
    parser.add_argument("--trade-date", default=panel_mod.DEFAULT_TRADE_DATE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    parser.add_argument("--limit", type=int, help="Only export the first N panel tickers")
    parser.add_argument(
        "--sources",
        default=",".join(SOURCE_TYPES),
        help="Comma-separated source types to fetch",
    )
    return parser.parse_args()


def _load_env(env_file: Path) -> None:
    """Load ingestion-relevant settings, never the stub flags or database URLs."""
    wanted = {
        "NEWS_API_KEY",
        "NEWSDATA_API_KEY",
        "SEC_USER_AGENT",
        "USER_AGENT",
        "REDDIT_SUBREDDITS",
    }
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        name, value = name.strip(), value.strip().strip("'\"")
        if name in wanted and value and not os.environ.get(name):
            os.environ[name] = value


def _build_sources() -> dict[str, Any]:
    from quorum.ingestion.news import NewsSource
    from quorum.ingestion.sec import SECEdgarSource
    from quorum.ingestion.social import SocialSource
    from quorum.ingestion.yahoo import YahooFinanceSource

    return {
        source.source_type: source
        for source in (YahooFinanceSource(), SECEdgarSource(), NewsSource(), SocialSource())
    }


async def _fetch_one(source: Any, ticker: str, *, attempts: int = 3) -> tuple[Any, str | None]:
    """Fetch one source with backoff; return (result, error)."""
    last_error: str | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await source.fetch(ticker), None
        except Exception as exc:
            last_error = str(exc)
            if attempt < attempts:
                await asyncio.sleep(1.0 * 2 ** (attempt - 1))
    return None, last_error


def _items_to_evidence(
    per_source: dict[str, Any],
    ticker: str,
) -> list[dict[str, Any]]:
    """Map adapter SourceItems onto the EvidenceItem shape the harness loads."""
    from quorum.ingestion.base import json_safe

    rows: list[dict[str, Any]] = []
    for source_type, result in per_source.items():
        if result is None:
            continue
        for index, item in enumerate(result.items):
            metadata = dict(item.metadata or {})
            if result.fetched_at and "retrieved_at" not in metadata:
                metadata["retrieved_at"] = result.fetched_at.isoformat()
            rows.append(
                {
                    "id": f"{ticker.lower()}-{source_type}-{index:03d}",
                    "source_type": source_type,
                    "source_ref": item.source_ref,
                    "content": item.content,
                    "span": item.span,
                    "metadata": json_safe(metadata),
                }
            )
    return rows


async def _main() -> int:
    args = _parse_args()
    _load_env(args.env_file)
    # Real network fetches: the ingestion stub must be off regardless of .env.
    os.environ.pop("QUORUM_INGESTION_STUB", None)

    cases = panel_mod.load_panel(args.panel, args.trade_date)
    if args.limit:
        cases = cases[: args.limit]
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]

    args.out.mkdir(parents=True, exist_ok=True)
    registry = _build_sources()
    missing = [s for s in sources if s not in registry]
    if missing:
        print(f"Unknown source types: {', '.join(missing)}", file=sys.stderr)
        return 1

    totals: dict[str, int] = dict.fromkeys(sources, 0)
    errors: dict[str, int] = dict.fromkeys(sources, 0)
    written = 0

    for index, case in enumerate(cases, start=1):
        fetched = await asyncio.gather(
            *(_fetch_one(registry[s], case.ticker) for s in sources)
        )
        per_result: dict[str, Any] = {}
        per_source: dict[str, int] = {}
        for source_type, (result, error) in zip(sources, fetched, strict=True):
            per_result[source_type] = result
            count = len(result.items) if result is not None else 0
            per_source[source_type] = count
            totals[source_type] = totals.get(source_type, 0) + count
            if error:
                errors[source_type] = errors.get(source_type, 0) + 1
                print(f"    {case.ticker}/{source_type}: {error[:90]}", file=sys.stderr)

        rows = _items_to_evidence(per_result, case.ticker)
        if not rows:
            print(f"[{index}/{len(cases)}] {case.ticker}: no evidence retrieved", file=sys.stderr)
            continue

        path = args.out / f"{case.ticker}.json"
        path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        written += 1
        detail = " ".join(f"{k}={v}" for k, v in sorted(per_source.items()))
        print(f"[{index}/{len(cases)}] {case.ticker}: {len(rows)} items ({detail})", flush=True)

    print(f"\nWrote {written}/{len(cases)} evidence files to {args.out}")
    print("Items by source:", {k: v for k, v in totals.items() if v})
    empty = [k for k, v in totals.items() if not v]
    if empty:
        print(f"NO ITEMS from: {', '.join(empty)} — report coverage honestly", file=sys.stderr)
    if any(errors.values()):
        print("Source errors:", {k: v for k, v in errors.items() if v}, file=sys.stderr)
    return 0 if written else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
