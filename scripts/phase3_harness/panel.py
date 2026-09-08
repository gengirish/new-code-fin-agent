"""Ticker panel, evidence construction, and price series for Phase III experiments."""

from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from quorum.agents.state import EvidenceItem
from quorum.ingestion.base import deterministic_seed

# 20 names across 8 GICS-style sectors. Kept fixed so runs are comparable across
# arms and across re-runs; extend deliberately, never ad hoc.
DEFAULT_PANEL: list[tuple[str, str]] = [
    ("AAPL", "Information Technology"),
    ("MSFT", "Information Technology"),
    ("NVDA", "Information Technology"),
    ("AVGO", "Information Technology"),
    ("JPM", "Financials"),
    ("BAC", "Financials"),
    ("GS", "Financials"),
    ("JNJ", "Health Care"),
    ("PFE", "Health Care"),
    ("UNH", "Health Care"),
    ("XOM", "Energy"),
    ("CVX", "Energy"),
    ("WMT", "Consumer Staples"),
    ("KO", "Consumer Staples"),
    ("TSLA", "Consumer Discretionary"),
    ("HD", "Consumer Discretionary"),
    ("CAT", "Industrials"),
    ("BA", "Industrials"),
    ("NEE", "Utilities"),
    ("DUK", "Utilities"),
]

DEFAULT_TRADE_DATE = "2026-06-01"

_MAJOR_DOMAINS = (
    "https://www.reuters.com/markets/",
    "https://www.bloomberg.com/news/",
    "https://www.wsj.com/articles/",
    "https://www.cnbc.com/2026/",
)
_BLOG_DOMAINS = (
    "https://seekingalpha.com/article/",
    "https://medium.com/@trader/",
    "https://www.fool.com/investing/",
)

_BULL_PHRASES = (
    "revenue growth accelerated and margins expanded",
    "management guided above consensus; momentum is strong",
    "the stock looks undervalued after the recent rally",
    "analysts see upside and are accumulating on strength",
)
_BEAR_PHRASES = (
    "revenue declined and margins contracted",
    "management guided below consensus; headwinds persist",
    "the stock looks overvalued after the selloff",
    "analysts see downside and are reducing exposure",
)
_HYPE_PHRASES = (
    "this is going to the moon, guaranteed",
    "shocking move incoming, you won't believe it",
    "the chart is about to skyrocket",
)


@dataclass(frozen=True)
class PanelCase:
    """One (ticker, trade date) unit of evaluation."""

    ticker: str
    sector: str
    trade_date: str


def load_panel(path: Path | None, trade_date: str) -> list[PanelCase]:
    """Load a panel JSON file, or return the default panel.

    Panel file shape: ``[{"ticker": "AAPL", "sector": "...", "trade_date": "..."}]``.
    ``sector`` and ``trade_date`` are optional per row.
    """
    if path is None:
        return [PanelCase(t, s, trade_date) for t, s in DEFAULT_PANEL]
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        PanelCase(
            ticker=str(row["ticker"]).upper(),
            sector=str(row.get("sector") or "Unclassified"),
            trade_date=str(row.get("trade_date") or trade_date),
        )
        for row in rows
    ]


def _rng(case: PanelCase, salt: str = "") -> random.Random:
    return random.Random(deterministic_seed(f"{case.ticker}:{case.trade_date}:{salt}"))


def _iso_days_before(trade_date: str, days: int) -> str:
    try:
        base = datetime.strptime(trade_date[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        base = datetime.now(UTC)
    return (base - timedelta(days=days)).date().isoformat()


def _slanted_text(rng: random.Random, lean: float, subject: str) -> str:
    """Text whose bullish/bearish lexicon matches ``lean`` in [-1, 1]."""
    bullish = rng.random() < (lean + 1.0) / 2.0
    phrase = rng.choice(_BULL_PHRASES if bullish else _BEAR_PHRASES)
    return f"{subject}: {phrase}."


def synthesize_evidence(case: PanelCase) -> list[EvidenceItem]:
    """Build a deterministic, provenance-shaped evidence set for one case.

    This is SYNTHETIC evidence: it exercises credibility scoring, contradiction
    detection, and the claim -> evidence binding contract without touching the
    network. Runs built on it are tagged ``evidence_source="synthetic"`` and must
    be reported as such. Use ``--evidence-dir`` to substitute evidence exported
    from a real ingestion run.
    """
    rng = _rng(case, "evidence")
    # A per-case "true" lean, plus per-source noise, so cross-analyst
    # contradictions arise naturally in some cases and not others.
    base_lean = rng.uniform(-1.0, 1.0)
    items: list[EvidenceItem] = []

    def add(
        index: int,
        source_type: str,
        content: str,
        *,
        url: str = "",
        published: str,
        span: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        meta: dict[str, Any] = {"url": url, "published_at": published, "title": span}
        if extra:
            meta.update(extra)
        items.append(
            EvidenceItem(
                id=f"{case.ticker.lower()}-{source_type}-{index:02d}",
                source_type=source_type,
                source_ref=url or f"{source_type}:{case.ticker}",
                content=content,
                span=span,
                metadata=meta,
            )
        )

    for i, form in enumerate(("10-K", "10-Q")):
        lean = base_lean + rng.uniform(-0.3, 0.3)
        add(
            i,
            "sec_edgar",
            _slanted_text(rng, lean, f"{form} Item 7 MD&A for {case.ticker}"),
            url=f"https://www.sec.gov/Archives/edgar/data/{case.ticker.lower()}/{form}.htm",
            published=_iso_days_before(case.trade_date, rng.randint(40, 400)),
            span=f"{form} Item 7",
            extra={"form_type": form},
        )

    for i in range(4):
        lean = base_lean + rng.uniform(-0.6, 0.6)
        domain = rng.choice(_MAJOR_DOMAINS if rng.random() < 0.65 else _BLOG_DOMAINS)
        add(
            i,
            "news",
            _slanted_text(rng, lean, f"Coverage of {case.ticker}"),
            url=f"{domain}{case.ticker.lower()}-{i}",
            published=_iso_days_before(case.trade_date, rng.randint(0, 45)),
            span=f"Article {i + 1}",
        )

    # Social deliberately leans against the fundamentals half the time, which is
    # what the social-vs-technical contradiction rule is meant to catch.
    social_lean = -base_lean if rng.random() < 0.5 else base_lean
    for i in range(3):
        text = _slanted_text(rng, social_lean + rng.uniform(-0.4, 0.4), f"${case.ticker}")
        if rng.random() < 0.35:
            text = f"{text} {rng.choice(_HYPE_PHRASES)}"
        add(
            i,
            "social",
            text,
            published=_iso_days_before(case.trade_date, rng.randint(0, 7)),
            span=f"Post {i + 1}",
            extra={"platform": rng.choice(("stocktwits", "r/stocks")), "sentiment": (
                "Bullish" if social_lean > 0 else "Bearish"
            )},
        )

    for i in range(2):
        lean = base_lean + rng.uniform(-0.4, 0.4)
        add(
            i,
            "yahoo_finance",
            _slanted_text(rng, lean, f"{case.ticker} price action and indicators"),
            url=f"https://finance.yahoo.com/quote/{case.ticker}",
            published=_iso_days_before(case.trade_date, i),
            span=f"OHLCV window {i + 1}",
        )

    return items


def load_evidence_dir(directory: Path, case: PanelCase) -> list[EvidenceItem] | None:
    """Load real exported evidence for a case, if present.

    Expected file: ``<dir>/<TICKER>.json`` containing a list of evidence dicts
    with ``id``, ``source_type``, ``source_ref``, ``content`` and optional
    ``span`` / ``metadata``.
    """
    path = directory / f"{case.ticker.upper()}.json"
    if not path.is_file():
        return None
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [EvidenceItem.model_validate(row) for row in rows]


def load_prices(directory: Path, case: PanelCase, horizon: int = 21) -> tuple[list[float], str]:
    """Return a close-price window starting at the trade date.

    Reads ``<dir>/<TICKER>.csv`` (columns ``date,close``) when available and
    returns ``("historical")``; otherwise generates a deterministic seeded random
    walk and returns ``("synthetic")``. The source is recorded on every run
    record so a synthetic-price backtest is never reported as a real one.
    """
    path = directory / f"{case.ticker.upper()}.csv"
    if path.is_file():
        rows: list[tuple[str, float]] = []
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                date = str(row.get("date") or row.get("Date") or "")[:10]
                raw = row.get("close") or row.get("Close")
                if not date or raw in (None, ""):
                    continue
                try:
                    rows.append((date, float(raw)))
                except ValueError:
                    continue
        rows.sort(key=lambda item: item[0])
        window = [close for date, close in rows if date >= case.trade_date][:horizon]
        if len(window) >= 6:
            return window, "historical"

    rng = _rng(case, "prices")
    drift = rng.uniform(-0.004, 0.004)
    vol = rng.uniform(0.008, 0.028)
    price = rng.uniform(40.0, 400.0)
    series = [round(price, 4)]
    for _ in range(horizon - 1):
        price *= math.exp(drift + vol * rng.gauss(0.0, 1.0))
        series.append(round(price, 4))
    return series, "synthetic"
