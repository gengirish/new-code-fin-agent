"""Structured output schemas per LangGraph node."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class PortfolioRating(StrEnum):
    BUY = "buy"
    OVERWEIGHT = "overweight"
    HOLD = "hold"
    UNDERWEIGHT = "underweight"
    SELL = "sell"


class TraderAction(StrEnum):
    BUY = "buy"
    HOLD = "hold"
    SELL = "sell"


class ClaimDraft(BaseModel):
    """Claim without agent metadata — filled in by the node."""

    text: str
    stance: Literal["bullish", "bearish", "neutral"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(min_length=1)


class AnalystNodeOutput(BaseModel):
    """Structured output for fundamentals / sentiment / news / technical analysts."""

    summary: str = Field(description="Two to four sentence analyst summary.")
    claims: list[ClaimDraft] = Field(min_length=1, max_length=5)


class BullDebateOutput(BaseModel):
    """Bull researcher structured turn."""

    thesis: str = Field(description="Bull case anchored in analyst claims.")
    claims: list[ClaimDraft] = Field(min_length=1, max_length=4)


class BearDebateOutput(BaseModel):
    """Bear researcher structured turn."""

    thesis: str = Field(description="Bear case anchored in analyst claims.")
    claims: list[ClaimDraft] = Field(min_length=1, max_length=4)


class RiskStance(StrEnum):
    AGGRESSIVE = "aggressive"
    CONSERVATIVE = "conservative"
    NEUTRAL = "neutral"


class RiskCommitteeOutput(BaseModel):
    """One risk committee member assessment."""

    stance: RiskStance
    assessment: str = Field(description="Risk view in two to four sentences.")
    claims: list[ClaimDraft] = Field(min_length=1, max_length=4)


class TraderNodeOutput(BaseModel):
    """Trader node — translates debate into a transaction proposal."""

    action: TraderAction
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)
    entry_price: float | None = None
    stop_loss: float | None = None
    position_sizing: str | None = None


class PortfolioManagerOutput(BaseModel):
    """Final rated decision with conviction and dissent."""

    rating: PortfolioRating
    executive_summary: str
    investment_thesis: str
    conviction: float = Field(ge=0.0, le=1.0)
    dissent_summary: str = Field(
        default="",
        description="Summary of strongest counter-arguments not fully resolved.",
    )
    price_target: float | None = None
    time_horizon: str | None = None
