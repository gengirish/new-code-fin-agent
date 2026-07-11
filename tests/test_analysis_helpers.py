"""Unit tests for analysis helper utilities."""

from __future__ import annotations

import pytest

from quorum.config import Settings
from quorum.services.analysis_helpers import apply_fast_demo_rounds, fast_demo_enabled


@pytest.mark.unit
def test_fast_demo_enabled_from_env() -> None:
    settings = Settings(app_env="production", demo_fast_runs=True)
    assert fast_demo_enabled({}, settings) is True


@pytest.mark.unit
def test_fast_demo_enabled_from_run_config() -> None:
    settings = Settings(app_env="development", demo_fast_runs=False)
    assert fast_demo_enabled({"demo_fast_runs": True}, settings) is True


@pytest.mark.unit
def test_fast_demo_disabled_by_default_in_dev() -> None:
    settings = Settings(app_env="development", demo_fast_runs=False)
    assert fast_demo_enabled({}, settings) is False


@pytest.mark.unit
def test_apply_fast_demo_rounds_sets_one_round() -> None:
    settings = Settings(app_env="production", demo_fast_runs=True)
    merged = apply_fast_demo_rounds({"max_debate_rounds": 2}, settings)
    assert merged["max_debate_rounds"] == 1
    assert merged["max_risk_rounds"] == 1


@pytest.mark.unit
def test_serialize_update_rejects_non_dict() -> None:
    from quorum.services.analysis_helpers import serialize_update

    assert serialize_update(()) == {}


@pytest.mark.unit
def test_format_agent_step_transcript_analyst() -> None:
    from quorum.services.analysis_helpers import format_agent_step_transcript

    text = format_agent_step_transcript(
        "fundamentals_analyst",
        {"fundamentals_summary": "Revenue growth remains strong."},
    )
    assert text == "Revenue growth remains strong."


@pytest.mark.unit
def test_format_agent_step_transcript_trader() -> None:
    from quorum.services.analysis_helpers import format_agent_step_transcript

    text = format_agent_step_transcript(
        "trader",
        {"draft_decision": {"action": "buy", "reasoning": "Risk/reward favors entry."}},
    )
    assert text == "buy: Risk/reward favors entry."


@pytest.mark.unit
def test_format_agent_step_transcript_portfolio_manager() -> None:
    from quorum.services.analysis_helpers import format_agent_step_transcript

    text = format_agent_step_transcript(
        "portfolio_manager",
        {
            "final_decision": {
                "executive_summary": "Overweight on durable growth.",
                "investment_thesis": "Margin expansion continues.",
                "dissent_summary": "Valuation is stretched.",
            }
        },
    )
    assert "Overweight on durable growth." in text
    assert "Investment thesis: Margin expansion continues." in text
    assert "Dissent: Valuation is stretched." in text
