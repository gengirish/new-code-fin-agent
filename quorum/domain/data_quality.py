"""Run data quality: where synthetic (stub) data entered a run, and the run mode it implies.

Pure functions. A run is ``live`` only when the LLM is live and every evidence item
came from a real fetch; ``degraded`` when the LLM is live but at least one ingestion
source was unreachable (or, for evidence ingested before live sources stopped
fabricating, contributed labelled stub evidence); ``stub`` when stub mode was chosen on
purpose (``QUORUM_LLM_STUB`` / missing LLM keys, or ``QUORUM_INGESTION_STUB``).

In live mode a source either returns real data or declines. A decline is either
``no_data`` (the vendor answered and has nothing: no SEC filings for an NSE company,
no social posts) -- an honest gap, not a degradation -- or ``unavailable`` (throttled,
network fault): the run went ahead without data it should have had, so it is degraded.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

RunMode = Literal["live", "degraded", "stub"]

RUN_MODES: tuple[RunMode, ...] = ("live", "degraded", "stub")

# Stub evidence a live run may still load: the labelled demo vendor, which is enabled
# only outside production (``ENABLE_MOCK_VENDOR``) and degrades the run on purpose.
LABELLED_DEMO_STUB_REASONS: tuple[str, ...] = ("mock_vendor_demo",)


def stub_reasons_allowed(*, ingestion_stub: bool) -> tuple[str, ...] | None:
    """Which stub evidence a run may load: ``None`` for all of it, else these reasons.

    Live sources stopped fabricating data (D10), but the placeholder posts, filings and
    headlines they wrote before that are still stored, and a run loads a ticker's newest
    evidence whatever run ingested it. Loaded, they reached the agents' prompts -- a
    "[STUB] $MSFT momentum looks strong" post became a bullish sentiment claim -- and
    marked every later run for that ticker degraded. They stay stored for the audit
    trail of the decisions that cited them; a live run does not load them. A run in
    ingestion stub mode is built from stub evidence on purpose and loads all of it.
    """
    return None if ingestion_stub else LABELLED_DEMO_STUB_REASONS


def _metadata(item: Any) -> Mapping[str, Any]:
    if isinstance(item, Mapping):
        return item.get("metadata") or {}
    return getattr(item, "metadata", None) or {}


def _source_type(item: Any) -> str:
    if isinstance(item, Mapping):
        return str(item.get("source_type") or "unknown")
    return str(getattr(item, "source_type", None) or "unknown")


def summarize_evidence_quality(evidence: Iterable[Any]) -> dict[str, Any]:
    """Summarise stub evidence per source type.

    ``evidence`` items are ``EvidenceItem`` models or dicts with ``source_type`` and
    ``metadata``; stub items carry ``metadata.stub = True`` and a ``stub_reason``.
    """
    sources: dict[str, dict[str, Any]] = {}
    total = 0
    stub_total = 0
    for item in evidence:
        total += 1
        source_type = _source_type(item)
        meta = _metadata(item)
        entry = sources.setdefault(
            source_type, {"items": 0, "stub_items": 0, "stub": False, "reasons": []}
        )
        entry["items"] += 1
        if meta.get("stub"):
            stub_total += 1
            entry["stub_items"] += 1
            entry["stub"] = True
            reason = str(meta.get("stub_reason") or "unspecified")
            if reason not in entry["reasons"]:
                entry["reasons"].append(reason)
    for entry in sources.values():
        entry["reasons"].sort()
    return {
        "evidence_count": total,
        "stub_evidence_count": stub_total,
        "sources": dict(sorted(sources.items())),
    }


def stubbed_sources(data_quality: Mapping[str, Any] | None) -> list[str]:
    """Source types that contributed stub evidence, sorted."""
    sources = (data_quality or {}).get("sources") or {}
    return sorted(name for name, entry in sources.items() if (entry or {}).get("stub"))


def unavailable_sources(data_quality: Mapping[str, Any] | None) -> list[str]:
    """Source types that were unreachable for the run (throttled, network), sorted."""
    declined = (data_quality or {}).get("declined_sources") or {}
    return sorted(
        name for name, entry in declined.items() if (entry or {}).get("reason") == "unavailable"
    )


DeclineReason = Literal["no_data", "unavailable"]

# The source whose "no data" means the symbol itself is wrong, not merely quiet.
PRIMARY_MARKET_SOURCE = "yahoo_finance"


def summarize_source_declines(ingestion_stats: Mapping[str, Any] | None) -> dict[str, Any]:
    """Sources that returned nothing in the run's ingestion, and why.

    ``ingestion_stats`` is ``IngestionRun.stats``. An opt-in source with no key
    (``not_configured``) was never enabled, so it is not a decline.
    """
    declines: dict[str, Any] = {}
    for name, entry in sorted(((ingestion_stats or {}).get("sources") or {}).items()):
        entry = entry or {}
        if entry.get("not_configured") or not entry.get("error") or entry.get("items"):
            continue
        reason: DeclineReason = "no_data" if entry.get("no_data") else "unavailable"
        declines[name] = {"reason": reason, "detail": str(entry["error"])}
    return declines


def market_data_missing(ingestion_stats: Mapping[str, Any] | None) -> bool:
    """True when the market source answered that it has no data for the symbol."""
    entry = ((ingestion_stats or {}).get("sources") or {}).get(PRIMARY_MARKET_SOURCE) or {}
    return bool(entry.get("no_data")) and not entry.get("items")


def no_market_data_message(symbol: str, ingestion_stats: Mapping[str, Any] | None) -> str:
    """User-facing reason a run cannot proceed, with "did you mean" listings if known."""
    entry = ((ingestion_stats or {}).get("sources") or {}).get(PRIMARY_MARKET_SOURCE) or {}
    suggestions = [s for s in entry.get("suggestions") or [] if s.get("symbol")]
    message = f"No market data for {symbol}."
    if suggestions:
        options = " or ".join(
            f"{s['symbol']} ({s['exchange']})" if s.get("exchange") else s["symbol"]
            for s in suggestions
        )
        return f"{message} Did you mean {options}?"
    return (
        f"{message} Check the symbol; NSE and BSE listings need the .NS or .BO suffix "
        "(for example TATASTEEL.NS)."
    )


def derive_run_mode(
    *,
    llm_stub: bool,
    ingestion_stub: bool = False,
    data_quality: Mapping[str, Any] | None = None,
) -> RunMode:
    """Mode for a run given the stub switches and its evidence summary."""
    if llm_stub or ingestion_stub:
        return "stub"
    quality = data_quality or {}
    if int(quality.get("stub_evidence_count") or 0) > 0:
        return "degraded"
    declined = quality.get("declined_sources") or {}
    if any((entry or {}).get("reason") == "unavailable" for entry in declined.values()):
        return "degraded"
    return "live"
