"""Ablation arms — variants of the production analysis graph, built here only.

``quorum/agents/graph.py`` stays untouched: the ``full`` arm below must remain a
faithful reconstruction of it, and the ablations differ from it in exactly one
documented respect each.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, StateGraph
from quorum.agents.graph import _debate_route, _risk_round_route
from quorum.agents.nodes.analysts import (
    fundamentals_analyst_node,
    news_analyst_node,
    sentiment_analyst_node,
    technical_analyst_node,
)
from quorum.agents.nodes.debate import (
    bear_researcher_node,
    bull_researcher_node,
    risk_aggressive_node,
    risk_conservative_node,
    risk_neutral_node,
)
from quorum.agents.nodes.portfolio_manager import portfolio_manager_node
from quorum.agents.nodes.trader import trader_node
from quorum.agents.nodes.trust import contradiction_detector_node, credibility_scorer_node
from quorum.agents.state import AgentState


@dataclass(frozen=True)
class Arm:
    """One experimental configuration."""

    key: str
    label: str
    description: str
    trust_layer: bool
    debate: bool


ARMS: dict[str, Arm] = {
    "full": Arm(
        key="full",
        label="Full system",
        description=(
            "Production topology: 4 analysts, credibility scorer, bounded bull/bear "
            "debate, trader, 3-member risk committee, contradiction detector, PM."
        ),
        trust_layer=True,
        debate=True,
    ),
    "no_trust": Arm(
        key="no_trust",
        label="No trust layer",
        description=(
            "Credibility scorer and contradiction detector removed. A neutral band "
            "is injected so PM conviction passes through unadjusted (beta = 1)."
        ),
        trust_layer=False,
        debate=True,
    ),
    "no_debate": Arm(
        key="no_debate",
        label="No debate",
        description=(
            "Bull and bear researchers removed; analysts feed the trader directly. "
            "Trust layer retained."
        ),
        trust_layer=True,
        debate=False,
    ),
    "no_trust_no_debate": Arm(
        key="no_trust_no_debate",
        label="Single pass",
        description="Neither the adversarial debate nor the trust layer — analysts to PM.",
        trust_layer=False,
        debate=False,
    ),
}


def _neutral_trust_node(state: AgentState) -> dict[str, Any]:
    """Stand-in for the trust layer in no-trust arms.

    The PM node defaults a missing ``confidence_band`` to ``"medium"``, which
    would silently apply a 0.9 conviction multiplier and contaminate the
    ablation. Injecting an explicit high band with no contradictions makes the
    conviction adjustment an identity, isolating the trust layer's true effect.
    """
    _ = state
    return {
        "confidence_band": "high",
        "contradictions": [],
        "source_credibility": [],
        "aggregate_credibility": None,
        "current_agent": "neutral_trust_passthrough",
    }


def build_arm_graph(arm: Arm) -> StateGraph:
    """Wire the graph variant for one arm."""
    graph = StateGraph(AgentState)

    graph.add_node("fundamentals_analyst", fundamentals_analyst_node)
    graph.add_node("sentiment_analyst", sentiment_analyst_node)
    graph.add_node("news_analyst", news_analyst_node)
    graph.add_node("technical_analyst", technical_analyst_node)
    graph.add_node("trader", trader_node)
    graph.add_node("risk_aggressive", risk_aggressive_node)
    graph.add_node("risk_conservative", risk_conservative_node)
    graph.add_node("risk_neutral", risk_neutral_node)
    graph.add_node("portfolio_manager", portfolio_manager_node)

    if arm.trust_layer:
        graph.add_node("credibility_scorer", credibility_scorer_node)
        graph.add_node("contradiction_detector", contradiction_detector_node)
    else:
        graph.add_node("credibility_scorer", _neutral_trust_node)

    if arm.debate:
        graph.add_node("bull_researcher", bull_researcher_node)
        graph.add_node("bear_researcher", bear_researcher_node)

    graph.set_entry_point("fundamentals_analyst")
    graph.add_edge("fundamentals_analyst", "sentiment_analyst")
    graph.add_edge("sentiment_analyst", "news_analyst")
    graph.add_edge("news_analyst", "technical_analyst")
    graph.add_edge("technical_analyst", "credibility_scorer")

    if arm.debate:
        graph.add_edge("credibility_scorer", "bull_researcher")
        graph.add_edge("bull_researcher", "bear_researcher")
        graph.add_conditional_edges(
            "bear_researcher",
            _debate_route,
            {"continue": "bull_researcher", "done": "trader"},
        )
    else:
        graph.add_edge("credibility_scorer", "trader")

    graph.add_edge("trader", "risk_aggressive")
    graph.add_edge("risk_aggressive", "risk_conservative")
    graph.add_edge("risk_conservative", "risk_neutral")

    tail = "contradiction_detector" if arm.trust_layer else "portfolio_manager"
    graph.add_conditional_edges(
        "risk_neutral",
        _risk_round_route,
        {"continue": "risk_aggressive", "done": tail},
    )
    if arm.trust_layer:
        graph.add_edge("contradiction_detector", "portfolio_manager")
    graph.add_edge("portfolio_manager", END)
    return graph


def compile_arm(arm: Arm) -> Any:
    """Compile an arm with no checkpointer and no HITL interrupt.

    The experiment measures the analytical pipeline; durability and the
    human-in-the-loop interrupt are verified separately by the test suite.
    """
    return build_arm_graph(arm).compile(checkpointer=None, interrupt_before=[])
