"""Shared serialization and parsing helpers for analysis graph persistence."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.config import Settings, get_settings
from quorum.agents.state import (
    AgentState,
    ClaimOutput,
    DebateRound,
    EvidenceItem,
    FinalDecision,
)
from quorum.domain.models import AnalysisRun, Evidence

_RESEARCHER_AGENTS = frozenset({"bull_researcher", "bear_researcher"})
_RISK_AGENTS = frozenset({"risk_aggressive", "risk_conservative", "risk_neutral"})


def debate_type_for_node(node_name: str, speaker: str) -> str:
    if node_name in _RISK_AGENTS or speaker.startswith("risk_"):
        return "risk"
    researcher_speakers = ("bull", "bear", "bull_researcher", "bear_researcher")
    if node_name in _RESEARCHER_AGENTS or speaker in researcher_speakers:
        return "researcher"
    return "researcher"


def parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def parse_claims(raw: Any) -> list[ClaimOutput]:
    if not raw:
        return []
    claims: list[ClaimOutput] = []
    for item in raw:
        if isinstance(item, ClaimOutput):
            claims.append(item)
        elif isinstance(item, dict):
            claims.append(ClaimOutput.model_validate(item))
    return claims


def parse_debate_rounds(raw: Any) -> list[DebateRound]:
    if not raw:
        return []
    rounds: list[DebateRound] = []
    for item in raw:
        if isinstance(item, DebateRound):
            rounds.append(item)
        elif isinstance(item, dict):
            rounds.append(DebateRound.model_validate(item))
    return rounds


def serialize_update(update: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(update, dict):
        return {}
    return {key: serialize_value(value) for key, value in update.items()}


def serialize_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: serialize_value(item) for key, item in value.items()}
    return value


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def fast_demo_enabled(config: dict, settings: Settings | None = None) -> bool:
    """True when env or per-run config requests shortened debate/risk rounds."""
    if "demo_fast_runs" in config or "demo_fast" in config:
        return _truthy(config.get("demo_fast_runs", config.get("demo_fast")))
    settings = settings or get_settings()
    return settings.app_env == "production" and settings.demo_fast_runs


def apply_fast_demo_rounds(config: dict, settings: Settings | None = None) -> dict:
    if not fast_demo_enabled(config, settings):
        return config
    merged = dict(config)
    merged["max_debate_rounds"] = 1
    merged["max_risk_rounds"] = 1
    return merged


def build_initial_state(
    run: AnalysisRun,
    evidence_rows: list[Evidence],
    *,
    lessons_context: list[str] | None = None,
) -> AgentState:
    config = apply_fast_demo_rounds(run.config or {})
    evidence_items = [
        EvidenceItem(
            id=str(row.id),
            source_type=row.source_type,
            source_ref=row.source_ref,
            content=row.content,
            span=row.span,
            metadata=dict(row.metadata_ or {}),
        )
        for row in evidence_rows
    ]
    merged_lessons = list(lessons_context or []) + list(config.get("lessons_context") or [])
    return {
        "run_id": str(run.id),
        "org_id": str(run.org_id),
        "ticker": run.ticker_symbol,
        "trade_date": str(config.get("trade_date") or date.today().isoformat()),
        "evidence": evidence_items,
        "claims": [],
        "debate_transcripts": [],
        "debate_rounds": 0,
        "max_debate_rounds": int(config.get("max_debate_rounds", 2)),
        "risk_rounds": 0,
        "max_risk_rounds": int(config.get("max_risk_rounds", 1)),
        "lessons_context": merged_lessons,
        "llm_cost_usd": 0.0,
        "stub_mode": stub_mode_enabled(),
        "messages": [],
        "current_agent": "",
    }


def extract_run_metrics(final_values: dict[str, Any]) -> tuple[float | None, float | None]:
    conviction: float | None = None
    final_decision = final_values.get("final_decision")
    if isinstance(final_decision, FinalDecision):
        conviction = final_decision.conviction
    elif isinstance(final_decision, dict):
        raw = final_decision.get("conviction")
        conviction = float(raw) if raw is not None else None
    cost_raw = final_values.get("llm_cost_usd")
    cost_usd = float(cost_raw) if cost_raw is not None else None
    return conviction, cost_usd


def extract_token_usage(final_values: dict[str, Any]) -> int | None:
    raw = final_values.get("llm_total_tokens")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def extract_trust_payload(final_values: dict[str, Any]) -> dict[str, Any]:
    """Serialize trust-layer outputs for persistence on analysis_runs.config."""
    return {
        "confidence_band": final_values.get("confidence_band"),
        "contradictions": final_values.get("contradictions") or [],
        "credibility_scores": final_values.get("credibility_scores") or {},
        "aggregate_credibility": final_values.get("aggregate_credibility"),
        "source_credibility": final_values.get("source_credibility") or [],
    }


def trust_from_run_config(config: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(config, dict):
        return {}
    trust = config.get("trust")
    return dict(trust) if isinstance(trust, dict) else {}
