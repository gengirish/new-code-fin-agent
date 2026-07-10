"""Contradiction detection and confidence band derivation — pure, stub-safe."""

from __future__ import annotations

import re
from typing import Any

_BULLISH_TERMS: tuple[str, ...] = (
    "bullish",
    "buy",
    "outperform",
    "overweight",
    "upside",
    "undervalued",
    "strong",
    "beat",
    "growth",
    "rally",
    "uptrend",
    "accumulate",
    "positive",
    "optimistic",
    "expansion",
    "momentum",
)
_BEARISH_TERMS: tuple[str, ...] = (
    "bearish",
    "sell",
    "underperform",
    "underweight",
    "downside",
    "overvalued",
    "weak",
    "miss",
    "decline",
    "selloff",
    "downtrend",
    "reduce",
    "negative",
    "pessimistic",
    "contraction",
    "headwind",
    "recession",
)

_WORD_RE = re.compile(r"[a-zA-Z']+")
_LEAN_THRESHOLD = 0.15

_REPORT_FIELD_MAP: dict[str, tuple[str, ...]] = {
    "sentiment": ("sentiment_report", "sentiment_summary"),
    "news": ("news_report", "news_summary"),
    "technical": ("technical_report", "technical_summary"),
    "fundamentals": ("fundamentals_report", "fundamentals_summary"),
}


def _lean(text: Any) -> float:
    if not text:
        return 0.0
    words = _WORD_RE.findall(str(text).lower())
    if not words:
        return 0.0
    bag = " ".join(words)
    bull = sum(bag.count(term) for term in _BULLISH_TERMS)
    bear = sum(bag.count(term) for term in _BEARISH_TERMS)
    total = bull + bear
    if total == 0:
        return 0.0
    return (bull - bear) / total


def _lean_label(score: float) -> str:
    if score >= _LEAN_THRESHOLD:
        return "bullish"
    if score <= -_LEAN_THRESHOLD:
        return "bearish"
    return "neutral"


def _excerpt(text: Any, max_len: int = 220) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    return cleaned[:max_len] + "…" if len(cleaned) > max_len else cleaned


def _severity_from_gap(gap: float) -> str:
    if gap >= 1.4:
        return "high"
    if gap >= 0.7:
        return "medium"
    return "low"


def _field(state: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = state.get(key)
        if str(value or "").strip():
            return str(value)
    return ""


def _evidence_source_type(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("source_type") or "")
    return str(getattr(item, "source_type", ""))


def _social_lean(sentiment_data: Any) -> float | None:
    if isinstance(sentiment_data, dict):
        msgs = sentiment_data.get("stocktwits_messages")
        if isinstance(msgs, list) and msgs:
            bull = sum(
                1 for msg in msgs if isinstance(msg, dict) and msg.get("sentiment") == "Bullish"
            )
            bear = sum(
                1 for msg in msgs if isinstance(msg, dict) and msg.get("sentiment") == "Bearish"
            )
            total = bull + bear
            if total:
                return (bull - bear) / total
    evidence = sentiment_data if isinstance(sentiment_data, list) else None
    if evidence is None and isinstance(sentiment_data, dict):
        evidence = sentiment_data.get("evidence")
    if not isinstance(evidence, list):
        return None
    bull = bear = 0
    for item in evidence:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        tag = str(meta.get("sentiment") or meta.get("tone") or "").lower()
        if tag == "bullish":
            bull += 1
        elif tag == "bearish":
            bear += 1
    total = bull + bear
    return (bull - bear) / total if total else None


def _aggregate_credibility(state: dict[str, Any]) -> float | None:
    cred = state.get("source_credibility")
    if not isinstance(cred, list) or not cred:
        return None
    values = [
        float(row["credibility"])
        for row in cred
        if isinstance(row, dict) and isinstance(row.get("credibility"), (int, float))
    ]
    if not values:
        return None
    return sum(values) / len(values)


def _confidence_band(
    contradictions: list[dict[str, Any]],
    avg_credibility: float | None,
) -> str:
    base = 0.65 if avg_credibility is None else avg_credibility
    penalty = 0.0
    weights = {"high": 0.25, "medium": 0.12, "low": 0.05}
    for row in contradictions:
        penalty += weights.get(str(row.get("severity", "low")), 0.05)
    score = base - penalty
    has_high = any(row.get("severity") == "high" for row in contradictions)
    if score >= 0.7 and not has_high:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def quorum_state_to_detector_input(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize Quorum AgentState field names for ``find_contradictions``."""
    view = dict(state)
    for _name, keys in _REPORT_FIELD_MAP.items():
        view[keys[0]] = _field(state, *keys)
    if "sentiment_data" not in view and isinstance(state.get("evidence"), list):
        social = [
            item.model_dump() if hasattr(item, "model_dump") else item
            for item in state["evidence"]
            if _evidence_source_type(item).lower() == "social"
        ]
        if social:
            view["sentiment_data"] = {"evidence": social}
    return view


def find_contradictions(
    state: dict[str, Any],
    llm: Any = None,
) -> tuple[list[dict[str, Any]], str]:
    contradictions: list[dict[str, Any]] = []
    if not isinstance(state, dict):
        return [], "low"

    bull_thesis = _field(state, "bull_thesis")
    bear_thesis = _field(state, "bear_thesis")
    if bull_thesis and bear_thesis:
        bull_lean = _lean(bull_thesis)
        bear_lean = _lean(bear_thesis)
        gap = abs(bull_lean - bear_lean)
        contradictions.append(
            {
                "topic": "Bull vs Bear thesis",
                "side_a": _excerpt(bull_thesis),
                "side_b": _excerpt(bear_thesis),
                "severity": _severity_from_gap(max(gap, 0.7)),
            }
        )

    leans: dict[str, float] = {}
    for name, keys in _REPORT_FIELD_MAP.items():
        text = _field(state, *keys)
        if text:
            score = _lean(text)
            if _lean_label(score) != "neutral":
                leans[name] = score

    names = list(leans)
    for left in range(len(names)):
        for right in range(left + 1, len(names)):
            first, second = names[left], names[right]
            if (leans[first] > 0) != (leans[second] > 0):
                gap = abs(leans[first] - leans[second])
                contradictions.append(
                    {
                        "topic": f"{first.capitalize()} vs {second.capitalize()} signal",
                        "side_a": f"{first.capitalize()} reads {_lean_label(leans[first])}",
                        "side_b": f"{second.capitalize()} reads {_lean_label(leans[second])}",
                        "severity": _severity_from_gap(gap),
                    }
                )

    social = _social_lean(state.get("sentiment_data"))
    tech_lean = leans.get("technical")
    if social is not None and tech_lean is not None and (social > 0) != (tech_lean > 0):
        gap = abs(social - tech_lean)
        contradictions.append(
            {
                "topic": "Social sentiment vs technicals",
                "side_a": f"Social chatter reads {_lean_label(social)}",
                "side_b": f"Technicals read {_lean_label(tech_lean)}",
                "severity": _severity_from_gap(gap),
            }
        )

    _ = llm
    band = _confidence_band(contradictions, _aggregate_credibility(state))
    return contradictions, band


def adjust_conviction_for_trust(
    base_conviction: float,
    *,
    confidence_band: str | None,
    contradictions: list[dict[str, Any]] | None,
) -> float:
    """Lower PM conviction when evidence quality or debate alignment is weak."""
    adjusted = float(base_conviction)
    if confidence_band == "low":
        adjusted *= 0.75
    elif confidence_band == "medium":
        adjusted *= 0.9
    high_severity = sum(
        1 for row in contradictions or [] if str(row.get("severity")) == "high"
    )
    adjusted -= 0.05 * high_severity
    return round(max(0.05, min(1.0, adjusted)), 3)


__all__ = [
    "adjust_conviction_for_trust",
    "find_contradictions",
    "quorum_state_to_detector_input",
]
