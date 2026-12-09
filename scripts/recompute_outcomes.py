"""Re-measure and re-score stored outcomes (QA defect D1). Dry run by default.

For every org, every stored outcome is re-measured from price_series (NaN
closes skipped), re-scored with quorum.domain.outcome_scoring, and compared
with what is stored. Prints three views of each org's metrics:

  legacy      what the journal showed before the fix (every outcome counted,
              stored was_correct, NaN/stub included)
  read-time   what the fixed API shows with no data change (NaN and stub
              outcomes UNSCORED)
  recomputed  what the fixed API would show after --apply

Repair only: a row is rewritten when it holds a non-finite return, or when
stub returns can be replaced with price_series data. A finite price_series
measurement is never overwritten (it is counted as "differ but kept").

Safety:
  * Default is a dry run inside a READ ONLY transaction, then rolled back.
  * --apply writes only to localhost/127.0.0.1 databases. A remote database
    also needs --allow-remote, and must never be production without the
    owner's explicit approval. Each changed decision gets an
    `outcomes_recomputed` audit-log entry with old and new values.

Usage:
  DATABASE_URL=postgresql+asyncpg://quorum:quorum@127.0.0.1:5432/quorum \
    python scripts/recompute_outcomes.py [--dry-run] [--apply] [--json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from quorum.config import get_settings
from quorum.domain.outcome_scoring import OutcomeResult, finite_or_none, horizon_sort_key
from quorum.infra.db import dispose_engine, get_session_factory
from quorum.services.outcome_recompute_service import (
    OutcomeRecomputePlan,
    OutcomeRecomputeService,
)
from sqlalchemy import text

IST = ZoneInfo("Asia/Kolkata")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _rates(pairs: list[tuple[OutcomeResult, bool]]) -> dict:
    """pairs: (result, measured_in_last_30d). UNSCORED is excluded."""
    scored = [(r, recent) for r, recent in pairs if r is not OutcomeResult.UNSCORED]
    correct = sum(1 for r, _ in scored if r is OutcomeResult.CORRECT)
    recent = [r for r, is_recent in scored if is_recent]
    return {
        "outcomes": len(pairs),
        "scored": len(scored),
        "correct": correct,
        "hit_rate": round(correct / len(scored), 4) if scored else None,
        "rolling_30d": (
            round(sum(1 for r in recent if r is OutcomeResult.CORRECT) / len(recent), 4)
            if recent
            else None
        ),
    }


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _summarise(plans: list[OutcomeRecomputePlan], cutoff: datetime) -> dict:
    recent_ids = {p.outcome_id for p in plans if p.measured_at >= cutoff}
    legacy = [
        (
            OutcomeResult.CORRECT if p.old_was_correct else OutcomeResult.MISS,
            p.outcome_id in recent_ids,
        )
        for p in plans
    ]
    read_time = [(p.old_result, p.outcome_id in recent_ids) for p in plans]
    recomputed = [(p.effective_result[0], p.outcome_id in recent_ids) for p in plans]
    return {
        "legacy": _rates(legacy),
        "read_time": _rates(read_time),
        "recomputed": _rates(recomputed),
        "changes": [
            {
                "outcome_id": str(p.outcome_id),
                "decision_id": str(p.decision_id),
                "ticker": p.ticker,
                "action": p.action,
                "horizon": p.horizon,
                "old": (
                    f"{_pct(finite_or_none(p.old_realized))} vs "
                    f"{p.old_benchmark_symbol or '?'} "
                    f"{_pct(finite_or_none(p.old_benchmark))} "
                    f"[{p.old_returns_source}] {p.old_result.value}"
                    + (f" ({p.old_reason.value})" if p.old_reason else "")
                ),
                "new": (
                    f"{_pct(p.new.realized_return)} vs {p.new.benchmark_symbol} "
                    f"{_pct(p.new.benchmark_return)} [{p.new.returns_source}] {p.new_result.value}"
                    + (f" ({p.new_reason.value})" if p.new_reason else "")
                ),
            }
            for p in sorted(plans, key=lambda p: (p.ticker, horizon_sort_key(p.horizon)))
            if p.actionable
        ],
        "differs_not_applied": sum(1 for p in plans if p.changed and not p.actionable),
    }


async def run(apply: bool) -> dict:
    settings = get_settings()
    factory = get_session_factory(settings)
    service = OutcomeRecomputeService(settings=settings)
    cutoff = datetime.now(UTC) - timedelta(days=30)
    report: dict = {
        "mode": "apply" if apply else "dry-run",
        "generated_at_ist": datetime.now(IST).strftime("%d/%m/%Y %H:%M"),
        "orgs": [],
    }
    try:
        async with factory() as session:
            org_ids = await service.list_active_org_ids(session)
        for org_id in org_ids:
            async with factory() as session:
                if not apply:
                    await session.execute(text("SET TRANSACTION READ ONLY"))
                plans = await service.plan(session, org_id)
                if not plans:
                    await session.rollback()
                    continue
                summary = _summarise(plans, cutoff)
                if apply:
                    summary["written"] = await service.apply(session, org_id, plans)
                    await session.commit()
                else:
                    await session.rollback()
                report["orgs"].append({"org_id": str(org_id), **summary})
    finally:
        await dispose_engine()
    return report


def _print(report: dict) -> None:
    print(f"Outcome recompute ({report['mode']}) — {report['generated_at_ist']} IST\n")
    if not report["orgs"]:
        print("No outcomes found.")
    for org in report["orgs"]:
        print(f"== org {org['org_id']}")
        for key, label in (
            ("legacy", "legacy (pre-fix UI)"),
            ("read_time", "read-time (fix, no data change)"),
            ("recomputed", "recomputed (after --apply)"),
        ):
            r = org[key]
            print(
                f"   {label:<32} hit={_pct(r['hit_rate']):>6} ({r['correct']}/{r['scored']} scored "
                f"of {r['outcomes']})  rolling30d={_pct(r['rolling_30d']):>6}"
            )
        print(
            f"   rows to repair: {len(org['changes'])}  "
            f"(differ but kept, real measurement: {org['differs_not_applied']})"
        )
        for c in org["changes"]:
            print(f"   - {c['ticker']} {c['action']} {c['horizon']}: {c['old']}  ->  {c['new']}")
        if "written" in org:
            print(f"   written: {org['written']}")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="default; read-only")
    parser.add_argument("--apply", action="store_true", help="write recomputed outcomes")
    parser.add_argument("--allow-remote", action="store_true", help="permit a non-local DB")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run are mutually exclusive")

    host = urlparse(get_settings().database_url.replace("+asyncpg", "")).hostname or ""
    if host not in LOCAL_HOSTS and not args.allow_remote:
        print(
            f"Refusing non-local database host {host!r}. Pass --allow-remote only with the "
            "owner's approval (never production without it).",
            file=sys.stderr,
        )
        return 2

    report = asyncio.run(run(apply=args.apply))
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
