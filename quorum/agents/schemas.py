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
    p_outperform: float | None = Field(
        default=None,
        description=(
            "Probability in [0, 1] that the ticker beats its benchmark over the next "
            "3 months. Validated and flagged downstream; never fabricated when absent."
        ),
    )


class TraderProposal(BaseModel):
    """Structured transaction proposal produced by the trader.

    The trader turns the debate synthesis into a concrete transaction: which
    3-tier action to take, the reasoning, and practical entry / stop / sizing
    levels. Reuses :class:`TraderAction` so the direction vocabulary stays
    single-sourced with :class:`TraderNodeOutput`.
    """

    action: TraderAction = Field(
        description="Transaction direction. Exactly one of buy / hold / sell.",
    )
    reasoning: str = Field(
        description=(
            "The case for this action, anchored in the analysts' reports and the "
            "debate synthesis. Two to four sentences."
        ),
    )
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    entry_price: float | None = Field(
        default=None,
        description="Optional entry price target in the instrument's quote currency.",
    )
    stop_loss: float | None = Field(
        default=None,
        description="Optional stop-loss price in the instrument's quote currency.",
    )
    position_sizing: str | None = Field(
        default=None,
        description="Optional sizing guidance, e.g. '5% of portfolio'.",
    )


class PMDecision(BaseModel):
    """Structured final decision produced by the Portfolio Manager.

    A leaner sibling of :class:`PortfolioManagerOutput`: it carries the 5-tier
    :class:`PortfolioRating` plus the action plan and thesis, and is the shape
    ``parse_rating`` recovery targets when a provider omits a clean rating.
    Reuses :class:`PortfolioRating` — the tier vocabulary is not duplicated.
    """

    rating: PortfolioRating = Field(
        description=(
            "Final position rating. Exactly one of buy / overweight / hold / "
            "underweight / sell, chosen from the analysts' debate."
        ),
    )
    executive_summary: str = Field(
        description=(
            "Concise action plan covering entry strategy, position sizing, key "
            "risk levels, and time horizon. Two to four sentences."
        ),
    )
    investment_thesis: str = Field(
        description="Detailed reasoning anchored in specific evidence from the debate.",
    )
    conviction: float = Field(ge=0.0, le=1.0, default=0.5)
    price_target: float | None = Field(
        default=None,
        description="Optional target price in the instrument's quote currency.",
    )
    time_horizon: str | None = Field(
        default=None,
        description="Optional recommended holding period, e.g. '3-6 months'.",
    )
