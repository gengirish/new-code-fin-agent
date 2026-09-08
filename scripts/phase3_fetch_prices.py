#!/usr/bin/env python
"""Download real close-price windows for the Phase III backtest panel.

Writes ``docs/phase3/data/prices/<TICKER>.csv`` with ``date,close`` columns.
Once these exist, ``phase3_experiments.py`` picks them up automatically and
records ``price_source="historical"`` instead of ``"synthetic"`` — which is the
difference between a reportable backtest and an illustrative one.

    python scripts/phase3_fetch_prices.py --trade-date 2026-06-01

Network + yfinance required; the experiment runner itself stays offline.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.phase3_harness import panel as panel_mod  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "data" / "prices"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, help="Panel JSON (default: built-in 20 names)")
    parser.add_argument("--trade-date", default=panel_mod.DEFAULT_TRADE_DATE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--lookahead-days",
        type=int,
        default=45,
        help="Calendar days of prices to keep after the trade date (>= 21 trading days)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        import yfinance as yf
    except ImportError:
        print("yfinance is required: pip install yfinance", file=sys.stderr)
        return 1

    cases = panel_mod.load_panel(args.panel, args.trade_date)
    args.out.mkdir(parents=True, exist_ok=True)

    start = datetime.strptime(args.trade_date[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    end = start + timedelta(days=args.lookahead_days)
    today = datetime.now(UTC)
    if end > today:
        print(
            f"WARNING: window ends {end.date()}, which is in the future. "
            "Choose an earlier --trade-date or the forward returns will be truncated.",
            file=sys.stderr,
        )

    written = 0
    for case in cases:
        try:
            frame = yf.Ticker(case.ticker).history(
                start=start.date().isoformat(),
                end=end.date().isoformat(),
                auto_adjust=True,
            )
        except Exception as exc:
            print(f"  {case.ticker}: FAILED ({exc})", file=sys.stderr)
            continue
        if frame is None or frame.empty:
            print(f"  {case.ticker}: no data in window", file=sys.stderr)
            continue

        path = args.out / f"{case.ticker}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["date", "close"])
            for index, close in zip(frame.index, frame["Close"], strict=False):
                writer.writerow([index.date().isoformat(), round(float(close), 4)])
        written += 1
        print(f"  {case.ticker}: {len(frame)} bars -> {path.name}")

    print(f"\nWrote {written}/{len(cases)} price files to {args.out}")
    return 0 if written else 1


if __name__ == "__main__":
    raise SystemExit(main())
