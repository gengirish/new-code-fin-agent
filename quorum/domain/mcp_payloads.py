"""JSON-safe payload builders for MCP tool responses. Pure functions, no I/O."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from quorum.domain.models import DebateTranscript, Decision, Evidence, Lesson, Outcome

DISCLAIMER = "Not investment advice."
_SUMMARY_LIMIT = 1500
_LICENSED_PLACEHOLDER = "[licensed content withheld]"

_BULL_SPEAKERS = frozenset({"bull", "bull_researcher"})
_BEAR_SPEAKERS = frozenset({"bear", "bear_researcher"})


def envelope(mode: str | None, **payload: Any) -> dict[str, Any]:
    """Every tool response carries the disclaimer and the run mode (live/stub/degraded)."""
    return {"disclaimer": DISCLAIMER, "mode": mode, **payload}


def _clip(text: str) -> str:
    return text if len(text) <= _SUMMARY_LIMIT else text[: _SUMMARY_LIMIT - 1] + "…"


def _last_by_speaker(rows: Iterable[DebateTranscript], speakers: frozenset[str]) -> str | None:
    matching = [row for row in rows if row.speaker in speakers]
    return _clip(matching[-1].content) if matching else None


def debate_summaries(rows: list[DebateTranscript]) -> dict[str, Any]:
    """Final bull/bear statement and each risk analyst's final statement."""
    ordered = sorted(rows, key=lambda row: (row.round, row.speaker))
    risk: dict[str, str] = {}
    for row in ordered:
        if row.debate_type == "risk":
            risk[row.speaker] = _clip(row.content)
    return {
        "bull": _last_by_speaker(ordered, _BULL_SPEAKERS),
        "bear": _last_by_speaker(ordered, _BEAR_SPEAKERS),
        "risk": risk,
    }


def source_url(row: Evidence) -> str | None:
    meta = row.metadata_ or {}
    for key in ("url", "source_url", "link"):
        value = meta.get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value
    return row.source_ref if row.source_ref.startswith(("http://", "https://")) else None


def is_licensed(row: Evidence) -> bool:
    """True when the span must not leave Quorum through MCP.

    Vendor-licensed evidence (``redistributable`` false) is withheld because vendor terms
    often bar passing their content to a third-party AI. The org's own uploads
    (``license == "customer_upload"``) are the caller's material and are returned.
    """
    if (row.metadata_ or {}).get("licensed"):
        return True
    return not row.redistributable and row.license != "customer_upload"


def evidence_payload(row: Evidence, *, include_content: bool = True) -> dict[str, Any]:
    licensed = is_licensed(row)
    payload: dict[str, Any] = {
        "id": str(row.id),
        "source_type": row.source_type,
        "source_ref": row.source_ref,
        "source_url": source_url(row),
        "span": row.span,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "retrieved_at": row.retrieved_at.isoformat() if row.retrieved_at else None,
        "licensed": licensed,
    }
    if include_content:
        payload["content"] = _LICENSED_PLACEHOLDER if licensed else row.content
    return payload


def decision_payload(decision: Decision) -> dict[str, Any]:
    return {
        "id": str(decision.id),
        "analysis_run_id": str(decision.analysis_run_id),
        "ticker": decision.ticker,
        "rating": decision.action,
        "conviction": decision.conviction,
        # Scoreable 3m forecast (plan 4.2); NULL on human-finalized runs, flags explain why.
        "p_outperform": decision.p_outperform,
        "p_outperform_flags": decision.p_outperform_flags,
        "finalization_source": decision.finalization_source,
        "thesis_summary": decision.thesis_summary,
        "dissent": decision.dissent_summary,
        "decided_at": decision.decided_at.isoformat(),
        "shipped_to": decision.shipped_to,
    }


def outcome_payload(outcome: Outcome) -> dict[str, Any]:
    return {
        "horizon": outcome.horizon,
        "realized_return": outcome.realized_return,
        "benchmark_return": outcome.benchmark_return,
        "benchmark_symbol": outcome.benchmark_symbol,
        "was_correct": outcome.was_correct,
        "returns_source": outcome.returns_source,
        "measured_at": outcome.measured_at.isoformat(),
    }


def lesson_payload(lesson: Lesson | None) -> dict[str, Any] | None:
    if lesson is None:
        return None
    return {
        "id": str(lesson.id),
        "text": lesson.text,
        "embedding_source": lesson.embedding_source,
        "created_at": lesson.created_at.isoformat(),
    }


def trust_fields(trust: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "confidence_band": trust.get("confidence_band"),
        "aggregate_credibility": trust.get("aggregate_credibility"),
        "contradictions": list(trust.get("contradictions") or []),
    }
