"""LangGraph topology — TradingAgents analyst → debate → trader → risk → PM."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, StateGraph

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

DEFAULT_MAX_DEBATE_ROUNDS = 2
DEFAULT_MAX_RISK_ROUNDS = 1


def _debate_route(state: AgentState) -> str:
    completed = int(state.get("debate_rounds") or 0)
    maximum = int(state.get("max_debate_rounds") or DEFAULT_MAX_DEBATE_ROUNDS)
    return "done" if completed >= maximum else "continue"


def _risk_round_route(state: AgentState) -> str:
    completed = int(state.get("risk_rounds") or 0)
    maximum = int(state.get("max_risk_rounds") or DEFAULT_MAX_RISK_ROUNDS)
    return "done" if completed >= maximum else "continue"


def build_analysis_graph() -> StateGraph:
    """Wire analyst → bull/bear debate → trader → risk committee → portfolio manager."""
    graph = StateGraph(AgentState)

    graph.add_node("fundamentals_analyst", fundamentals_analyst_node)
    graph.add_node("sentiment_analyst", sentiment_analyst_node)
    graph.add_node("news_analyst", news_analyst_node)
    graph.add_node("technical_analyst", technical_analyst_node)
    graph.add_node("credibility_scorer", credibility_scorer_node)
    graph.add_node("bull_researcher", bull_researcher_node)
    graph.add_node("bear_researcher", bear_researcher_node)
    graph.add_node("trader", trader_node)
    graph.add_node("risk_aggressive", risk_aggressive_node)
    graph.add_node("risk_conservative", risk_conservative_node)
    graph.add_node("risk_neutral", risk_neutral_node)
    graph.add_node("contradiction_detector", contradiction_detector_node)
    graph.add_node("portfolio_manager", portfolio_manager_node)

    graph.set_entry_point("fundamentals_analyst")
    graph.add_edge("fundamentals_analyst", "sentiment_analyst")
    graph.add_edge("sentiment_analyst", "news_analyst")
    graph.add_edge("news_analyst", "technical_analyst")
    graph.add_edge("technical_analyst", "credibility_scorer")
    graph.add_edge("credibility_scorer", "bull_researcher")
    graph.add_edge("bull_researcher", "bear_researcher")
    graph.add_conditional_edges(
        "bear_researcher",
        _debate_route,
        {"continue": "bull_researcher", "done": "trader"},
    )
    graph.add_edge("trader", "risk_aggressive")
    graph.add_edge("risk_aggressive", "risk_conservative")
    graph.add_edge("risk_conservative", "risk_neutral")
    graph.add_conditional_edges(
        "risk_neutral",
        _risk_round_route,
        {"continue": "risk_aggressive", "done": "contradiction_detector"},
    )
    graph.add_edge("contradiction_detector", "portfolio_manager")
    graph.add_edge("portfolio_manager", END)
    return graph


def compile_analysis_graph(
    checkpointer: Any = None,
    *,
    interrupt_before: list[str] | None = None,
) -> Any:
    """Compile the analysis graph with optional checkpointer and HITL interrupts."""
    builder = build_analysis_graph()
    interrupts = ["portfolio_manager"] if interrupt_before is None else interrupt_before
    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=interrupts,
    )
