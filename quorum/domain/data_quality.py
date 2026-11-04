"""Run data quality: where synthetic (stub) data entered a run, and the run mode it implies.

Pure functions. A run is ``live`` only when the LLM is live and every evidence item
came from a real fetch; ``degraded`` when the LLM is live but at least one ingestion
source fell back to labelled stub evidence; ``stub`` when stub mode was chosen on purpose
(``QUORUM_LLM_STUB`` / missing LLM keys, or ``QUORUM_INGESTION_STUB``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

RunMode = Literal["live", "degraded", "stub"]

RUN_MODES: tuple[RunMode, ...] = ("live", "degraded", "stub")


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


def derive_run_mode(
    *,
    llm_stub: bool,
    ingestion_stub: bool = False,
    data_quality: Mapping[str, Any] | None = None,
) -> RunMode:
    """Mode for a run given the stub switches and its evidence summary."""
    if llm_stub or ingestion_stub:
        return "stub"
    if int((data_quality or {}).get("stub_evidence_count") or 0) > 0:
        return "degraded"
    return "live"
