"""Audit stored outcomes for non-finite returns (QA defect D1). Read-only.

Lists every outcome whose benchmark_return or realized_return is NaN, ±Infinity
or NULL, and shows how each org's Hit rate, per-horizon rate and Rolling 30D
would change if those outcomes were UNSCORED (excluded from numerators and
denominators) instead of counted as misses. Also shows the same metrics with
stub-sourced outcomes excluded, for the product decision on that question.

Also counts non-finite closes in price_series, the root cause: yfinance NaN bars
pass the `is not None` check in ingestion_service._fetch_yfinance_ohlcv_sync.

Safety:
  * The transaction is opened READ ONLY; Postgres rejects any write.
  * Only localhost/127.0.0.1 hosts are allowed unless --allow-remote-read is
    given. Do not point this at production without the owner's approval.
  * --dry-run is the only mode (accepted for symmetry with recompute scripts).

Usage:
  DATABASE_URL=postgresql+asyncpg://quorum:quorum@127.0.0.1:5432/quorum \
    python scripts/audit_outcomes.py --dry-run [--json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

IST = ZoneInfo("Asia/Kolkata")
HORIZON_ORDER = {"1w": 0, "1m": 1, "3m": 2}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass
class Rates:
    scored: int = 0
    correct: int = 0
    hit_rate: float | None = None
    by_horizon: dict[str, str] = field(default_factory=dict)
    rolling_30d: float | None = None


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


def _fmt_pct(value: float | None) -> str:
    return "—" if not _finite(value) else f"{value * 100:.1f}%"


def _fmt_ist(ts: datetime) -> str:
    return ts.astimezone(IST).strftime("%d/%m/%Y %H:%M")


def _rates(rows: list[dict], now: datetime) -> Rates:
    out = Rates(scored=len(rows), correct=sum(1 for r in rows if r["was_correct"]))
    out.hit_rate = round(out.correct / out.scored, 4) if out.scored else None
    for horizon in sorted({r["horizon"] for r in rows}, key=lambda h: HORIZON_ORDER.get(h, 9)):
        h_rows = [r for r in rows if r["horizon"] == horizon]
        h_ok = sum(1 for r in h_rows if r["was_correct"])
        out.by_horizon[horizon] = f"{h_ok}/{len(h_rows)}"
    recent = [r for r in rows if r["measured_at"] >= now - timedelta(days=30)]
    if recent:
        out.rolling_30d = round(sum(1 for r in recent if r["was_correct"]) / len(recent), 4)
    return out


def _engine_url(raw: str) -> str:
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+asyncpg://", 1)
    if raw.startswith("postgres://"):
        return raw.replace("postgres://", "postgresql+asyncpg://", 1)
    return raw


async def audit(url: str) -> dict:
    engine = create_async_engine(_engine_url(url))
    now = datetime.now(UTC)
    report: dict = {"generated_at_ist": _fmt_ist(now), "orgs": [], "price_series_nan": []}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            orgs = (
                await conn.execute(text("SELECT id, name FROM organizations ORDER BY name"))
            ).all()
            for org_id, org_name in orgs:
                await conn.execute(
                    text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(org_id)}
                )
                rows = [
                    dict(r._mapping)
                    for r in (
                        await conn.execute(
                            text(
                                "SELECT o.id, o.decision_id, d.ticker, d.action, o.horizon, "
                                "o.realized_return, o.benchmark_return, o.benchmark_symbol, "
                                "o.returns_source, o.was_correct, o.measured_at "
                                "FROM outcomes o JOIN decisions d ON d.id = o.decision_id "
                                "WHERE o.org_id = :o"
                            ),
                            {"o": str(org_id)},
                        )
                    ).all()
                ]
                if not rows:
                    continue
                bad = [
                    r
                    for r in rows
                    if not (_finite(r["realized_return"]) and _finite(r["benchmark_return"]))
                ]
                good = [r for r in rows if r not in bad]
                real = [r for r in good if r["returns_source"] != "stub"]
                report["orgs"].append(
                    {
                        "org_id": str(org_id),
                        "org_name": org_name,
                        "outcomes": len(rows),
                        "non_finite": len(bad),
                        "stub_sourced": sum(1 for r in rows if r["returns_source"] == "stub"),
                        "current": asdict(_rates(rows, now)),
                        "nan_unscored": asdict(_rates(good, now)),
                        "nan_and_stub_unscored": asdict(_rates(real, now)),
                        "non_finite_rows": [
                            {
                                "outcome_id": str(r["id"]),
                                "decision_id": str(r["decision_id"]),
                                "ticker": r["ticker"],
                                "action": r["action"],
                                "horizon": r["horizon"],
                                "realized": _fmt_pct(r["realized_return"]),
                                "benchmark": _fmt_pct(r["benchmark_return"]),
                                "benchmark_symbol": r["benchmark_symbol"],
                                "returns_source": r["returns_source"],
                                "stored_result": "CORRECT" if r["was_correct"] else "MISS",
                                "measured_at_ist": _fmt_ist(r["measured_at"]),
                            }
                            for r in sorted(bad, key=lambda r: r["measured_at"])
                        ],
                    }
                )
                nan_closes = (
                    await conn.execute(
                        text(
                            "SELECT t.symbol, count(*) AS n, min(p.date) AS first, "
                            "max(p.date) AS last FROM price_series p "
                            "JOIN tickers t ON t.id = p.ticker_id "
                            "WHERE p.org_id = :o AND p.close IN "
                            "('NaN'::float8, 'Infinity'::float8, '-Infinity'::float8) "
                            "GROUP BY t.symbol ORDER BY n DESC"
                        ),
                        {"o": str(org_id)},
                    )
                ).all()
                for symbol, n, first, last in nan_closes:
                    report["price_series_nan"].append(
                        {
                            "org_name": org_name,
                            "symbol": symbol,
                            "rows": n,
                            "first": first.strftime("%d/%m/%Y"),
                            "last": last.strftime("%d/%m/%Y"),
                        }
                    )
            await conn.rollback()
    finally:
        await engine.dispose()
    return report


def _print_text(report: dict) -> None:
    print(f"Outcome audit (read-only) — {report['generated_at_ist']} IST\n")
    if not report["orgs"]:
        print("No outcomes found.")
    for org in report["orgs"]:
        print(f"== {org['org_name']} ({org['org_id']})")
        print(
            f"   outcomes={org['outcomes']}  non-finite={org['non_finite']}  "
            f"stub-sourced={org['stub_sourced']}"
        )
        for label, key in (
            ("current (as stored)", "current"),
            ("NaN → UNSCORED", "nan_unscored"),
            ("NaN + stub → UNSCORED", "nan_and_stub_unscored"),
        ):
            r = org[key]
            print(
                f"   {label:<24} hit={_fmt_pct(r['hit_rate']):>6} "
                f"({r['correct']}/{r['scored']})  rolling30d={_fmt_pct(r['rolling_30d']):>6}  "
                f"by_horizon={r['by_horizon']}"
            )
        for row in org["non_finite_rows"]:
            print(
                f"   - {row['ticker']} {row['action']} {row['horizon']}: "
                f"return {row['realized']} vs {row['benchmark_symbol']} {row['benchmark']} "
                f"[{row['returns_source']}] stored={row['stored_result']} "
                f"measured {row['measured_at_ist']} outcome={row['outcome_id']}"
            )
        print()
    if report["price_series_nan"]:
        print("Non-finite closes in price_series (root cause of NaN returns):")
        for row in report["price_series_nan"]:
            print(
                f"   {row['org_name']}: {row['symbol']} {row['rows']} rows "
                f"{row['first']}..{row['last']}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", default=True, help="always on")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--allow-remote-read",
        action="store_true",
        help="permit a non-local host (needs the owner's approval for production)",
    )
    args = parser.parse_args()

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set.", file=sys.stderr)
        return 2
    host = urlparse(_engine_url(url).replace("+asyncpg", "")).hostname or ""
    if host not in LOCAL_HOSTS and not args.allow_remote_read:
        print(
            f"Refusing non-local host {host!r}. Pass --allow-remote-read only with approval.",
            file=sys.stderr,
        )
        return 2

    report = asyncio.run(audit(url))
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print_text(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
