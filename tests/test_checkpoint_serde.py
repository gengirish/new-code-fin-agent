"""The checkpoint serializer allows exactly the classes our graph state stores."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from langgraph._internal._serde import collect_allowlist_from_schemas
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.serde.event_hooks import register_serde_event_listener
from pydantic import BaseModel
from quorum.agents.graph_runtime import _normalize_psycopg_conninfo, checkpoint_serializer
from quorum.agents.state import (
    CHECKPOINT_TYPES,
    AgentState,
    ClaimOutput,
    DebateRound,
    DecisionDraft,
    EvidenceItem,
    FinalDecision,
)


class _NotInState(BaseModel):
    value: int = 1


@pytest.fixture
def serde_events() -> Iterator[list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    unregister = register_serde_event_listener(lambda e: events.append(dict(e)))
    yield events
    unregister()


def _state() -> dict[str, Any]:
    """One instance of every class AgentState can carry, nested the way the graph nests them."""
    claim = ClaimOutput(
        text="Margins expand", stance="bullish", confidence=0.7, evidence_ids=["e1"], agent="bull"
    )
    return {
        "claim": claim,
        "debate": DebateRound(round_number=1, agent="bull", summary="up", claims=[claim]),
        "evidence": EvidenceItem(
            id="e1", source_type="news", source_ref="ref", content="c", metadata={"k": 1}
        ),
        "draft": DecisionDraft(action="hold", reasoning="r", confidence=0.6),
        "final": FinalDecision(
            rating="hold", executive_summary="s", investment_thesis="t", conviction=0.6
        ),
    }


def test_allowlist_matches_every_model_agent_state_can_hold() -> None:
    """Fails when AgentState gains a model that CHECKPOINT_TYPES does not list.

    Uses LangGraph's own schema walk (what it applies under LANGGRAPH_STRICT_MSGPACK).
    """
    derived = {
        key
        for key in collect_allowlist_from_schemas(schemas=[AgentState])
        if key[0].startswith("quorum.")
    }
    assert derived == {(c.__module__, c.__name__) for c in CHECKPOINT_TYPES}


def test_state_types_round_trip_without_warnings(serde_events: list[dict[str, Any]]) -> None:
    serde = checkpoint_serializer()
    state = _state()

    restored = serde.loads_typed(serde.dumps_typed(state))

    assert {name: type(obj) for name, obj in restored.items()} == {
        name: type(obj) for name, obj in state.items()
    }
    assert restored == state
    assert [e for e in serde_events if e.get("kind", "").startswith("msgpack_")] == []


def test_a_class_outside_the_state_is_refused(serde_events: list[dict[str, Any]]) -> None:
    serde = checkpoint_serializer()

    restored = serde.loads_typed(serde.dumps_typed({"x": _NotInState()}))

    assert not isinstance(restored["x"], _NotInState)
    assert {"kind": "msgpack_blocked", "module": __name__, "name": "_NotInState"} in [
        {k: e.get(k) for k in ("kind", "module", "name")} for e in serde_events
    ]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_postgres_checkpoint_restores_state_types(
    migrated_db: str, serde_events: list[dict[str, Any]]
) -> None:
    """The saver the runtime builds stores and reloads every state class as itself."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    state = _state()
    async with AsyncPostgresSaver.from_conn_string(
        _normalize_psycopg_conninfo(migrated_db), serde=checkpoint_serializer()
    ) as saver:
        await saver.setup()
        config = {"configurable": {"thread_id": f"serde-{uuid4()}", "checkpoint_ns": ""}}
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = dict(state)
        versions = {name: 1 for name in state}
        checkpoint["channel_versions"] = dict(versions)
        saved = await saver.aput(config, checkpoint, {}, versions)
        loaded = await saver.aget_tuple(saved)

    assert loaded is not None
    values = loaded.checkpoint["channel_values"]
    for name, obj in state.items():
        assert type(values[name]) is type(obj)
        assert values[name] == obj
    assert [e for e in serde_events if e.get("kind", "").startswith("msgpack_")] == []
    assert {type(o) for o in state.values()} == {
        ClaimOutput,
        DebateRound,
        EvidenceItem,
        DecisionDraft,
        FinalDecision,
    }
