"""MCP server at /mcp: auth, tool listing, tool behavior, scopes, and audit."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from quorum.domain.models import AnalysisRun, AuditLog, Organization
from quorum.infra.db import set_org_context
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api_key_helpers import issue_key, seed_completed_run

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

EXPECTED_TOOLS = {
    "start_analysis",
    "get_run_status",
    "get_thesis",
    "search_journal",
    "get_decision",
    "get_calibration",
    "get_evidence",
}
_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@asynccontextmanager
async def mcp_client(app: FastAPI, raw_key: str | None) -> AsyncIterator[AsyncClient]:
    headers = dict(_HEADERS)
    if raw_key:
        headers["Authorization"] = f"Bearer {raw_key}"
    # ASGITransport does not run the app lifespan, which starts the MCP session manager.
    async with (
        app.state.mcp.session_manager.run(),
        AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", headers=headers
        ) as client,
    ):
        yield client


async def rpc(client: AsyncClient, method: str, params: dict[str, Any] | None = None) -> Any:
    response = await client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def call_tool(client: AsyncClient, name: str, **arguments: Any) -> dict[str, Any]:
    body = await rpc(client, "tools/call", {"name": name, "arguments": arguments})
    return body["result"]


def structured(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result
    return result["structuredContent"]


@pytest_asyncio.fixture
async def seeded(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> dict[str, UUID]:
    return await seed_completed_run(session_factory, org_a)


async def test_unauthenticated_requests_are_401(app: FastAPI, session_factory: Any) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    async with mcp_client(app, None) as client:
        response = await client.post("/mcp", json=ping)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Bearer")
        bad = await client.post(
            "/mcp", json=ping, headers={"Authorization": "Bearer quorum_not-a-real-key"}
        )
        assert bad.status_code == 401


async def test_list_tools_exposes_only_the_v1_tools_and_no_approval_tool(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["read"])
    async with mcp_client(app, raw) as client:
        body = await rpc(client, "tools/list")
    names = {tool["name"] for tool in body["result"]["tools"]}
    assert names == EXPECTED_TOOLS
    assert not {n for n in names if "approve" in n or "resume" in n or "edit" in n}


async def test_get_thesis_returns_claims_with_evidence_disclaimer_and_mode(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["runs:read"])
    async with mcp_client(app, raw) as client:
        thesis = structured(await call_tool(client, "get_thesis", run_id=str(seeded["run_id"])))

    assert thesis["disclaimer"] == "Not investment advice."
    assert thesis["mode"] == "stub"
    assert thesis["rating"] == "buy"
    assert thesis["conviction"] == pytest.approx(0.72)
    assert thesis["dissent"] == "Bear: customer concentration."
    assert thesis["debate"]["bull"].startswith("Bull case")
    assert thesis["debate"]["bear"].startswith("Bear case")
    assert "risk_conservative" in thesis["debate"]["risk"]
    assert thesis["confidence_band"] == "medium"
    [claim] = thesis["claims"]
    [evidence] = claim["evidence"]
    assert evidence["id"] == str(seeded["evidence_id"])
    assert evidence["span"] == "p.12"
    assert evidence["source_url"] == "https://www.sec.gov/Archives/example-10k"


async def test_run_status_decision_calibration_and_evidence_tools(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["read"])
    async with mcp_client(app, raw) as client:
        status = structured(await call_tool(client, "get_run_status", run_id=str(seeded["run_id"])))
        assert status["status"] == "completed" and status["mode"] == "stub"

        decision = structured(
            await call_tool(client, "get_decision", decision_id=str(seeded["decision_id"]))
        )
        assert decision["decision"]["rating"] == "buy"
        assert decision["outcomes"] == [] and decision["lesson"] is None

        found = structured(await call_tool(client, "search_journal", ticker="nvda", rating="BUY"))
        assert found["count"] == 1
        assert (
            structured(await call_tool(client, "search_journal", since="2999-01-01"))["count"] == 0
        )

        calibration = structured(await call_tool(client, "get_calibration"))
        assert calibration["total_outcomes"] == 0
        # Nothing scored: no hit rate, rather than a fabricated 0% (QA D1).
        assert calibration["hit_rate"] is None
        assert calibration["rolling_30d_accuracy"] is None
        assert calibration["scored_outcomes"] == 0
        assert calibration["disclaimer"] == "Not investment advice."

        evidence = structured(
            await call_tool(client, "get_evidence", evidence_id=str(seeded["evidence_id"]))
        )
        assert evidence["evidence"]["content"].startswith("Data-center revenue")
        assert evidence["mode"] == "stub"


async def test_missing_scope_is_denied_and_audited(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    key_id, raw = await issue_key(session_factory, org_a, ["runs:read"])
    async with mcp_client(app, raw) as client:
        denied_journal = await call_tool(client, "get_calibration")
        denied_write = await call_tool(client, "start_analysis", ticker="NVDA")
        denied_evidence = await call_tool(
            client, "get_evidence", evidence_id=str(seeded["evidence_id"])
        )
    for result in (denied_journal, denied_write, denied_evidence):
        assert result["isError"] is True
        assert "missing required scope" in result["content"][0]["text"]

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.org_id == org_a.id, AuditLog.action == "mcp_tool_called"
                    )
                )
            )
            .scalars()
            .all()
        )
    denied = [r for r in rows if r.metadata_["allowed"] is False]
    assert {r.metadata_["tool"] for r in denied} == {
        "get_calibration",
        "start_analysis",
        "get_evidence",
    }
    assert all(r.resource_id == key_id for r in denied)
    # A denied start_analysis never created a run.
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        runs = (
            (await session.execute(select(AnalysisRun).where(AnalysisRun.org_id == org_a.id)))
            .scalars()
            .all()
        )
    assert all(run.id == seeded["run_id"] for run in runs)


async def test_start_analysis_queues_and_returns_immediately_under_stub_env(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    analysis_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued: list[dict[str, Any]] = []

    async def fake_enqueue(_settings: Any, **kwargs: Any) -> None:
        queued.append(kwargs)

    monkeypatch.setattr("quorum.services.mcp_tool_service.enqueue_analysis_job", fake_enqueue)
    key_id, raw = await issue_key(session_factory, org_a, ["runs:write"])
    async with mcp_client(app, raw) as client:
        result = structured(await call_tool(client, "start_analysis", ticker="nvda"))

    assert result["mode"] == "stub"
    assert result["disclaimer"] == "Not investment advice."
    assert result["status"] == "pending"
    run_id = UUID(result["run_id"])
    assert queued == [{"run_id": run_id, "org_id": org_a.id, "ticker": "NVDA"}]

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = (
            await session.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
        ).scalar_one()
        assert run.ticker_symbol == "NVDA" and run.status == "pending"
        audits = (
            (await session.execute(select(AuditLog).where(AuditLog.org_id == org_a.id)))
            .scalars()
            .all()
        )
    tool_audit = next(a for a in audits if a.action == "mcp_tool_called")
    assert tool_audit.metadata_["tool"] == "start_analysis"
    assert tool_audit.metadata_["ticker"] == "nvda"
    assert tool_audit.metadata_["key_id"] == str(key_id)
    created = next(a for a in audits if a.action == "analysis_run_created")
    assert created.metadata_["source"] == "mcp"


async def test_start_analysis_queue_failure_marks_run_failed(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    analysis_stub_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken_enqueue(*_a: Any, **_k: Any) -> None:
        raise ConnectionError("redis down")

    monkeypatch.setattr("quorum.services.mcp_tool_service.enqueue_analysis_job", broken_enqueue)
    _, raw = await issue_key(session_factory, org_a, ["runs:write"])
    async with mcp_client(app, raw) as client:
        result = await call_tool(client, "start_analysis", ticker="AAPL")
    assert result["isError"] is True
    assert "queue unavailable" in result["content"][0]["text"].lower()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = (
            (await session.execute(select(AnalysisRun).where(AnalysisRun.org_id == org_a.id)))
            .scalars()
            .one()
        )
    assert run.status == "failed"


async def test_start_analysis_validates_inputs(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    analysis_stub_env: None,
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["runs:write"])
    async with mcp_client(app, raw) as client:
        bad_ticker = await call_tool(client, "start_analysis", ticker="NV DA; DROP")
        future = await call_tool(client, "start_analysis", ticker="NVDA", as_of="2999-01-01")
    assert bad_ticker["isError"] and "ticker" in bad_ticker["content"][0]["text"]
    assert future["isError"] and "future" in future["content"][0]["text"]


async def test_other_orgs_data_is_not_readable(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_b: Organization,
    seeded: dict[str, UUID],
) -> None:
    _, raw_b = await issue_key(session_factory, org_b, ["read"])
    async with mcp_client(app, raw_b) as client:
        run = await call_tool(client, "get_thesis", run_id=str(seeded["run_id"]))
        decision = await call_tool(client, "get_decision", decision_id=str(seeded["decision_id"]))
        evidence = await call_tool(client, "get_evidence", evidence_id=str(seeded["evidence_id"]))
        missing = await call_tool(client, "get_run_status", run_id=str(uuid4()))
    for result in (run, decision, evidence, missing):
        assert result["isError"] is True
        assert "not found" in result["content"][0]["text"].lower()


async def test_licensed_evidence_content_is_withheld(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    from quorum.domain.models import Evidence

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = (
            await session.execute(select(Evidence).where(Evidence.id == seeded["evidence_id"]))
        ).scalar_one()
        row.metadata_ = {"licensed": True}
        await session.commit()
    _, raw = await issue_key(session_factory, org_a, ["evidence:read"])
    async with mcp_client(app, raw) as client:
        result = structured(
            await call_tool(client, "get_evidence", evidence_id=str(seeded["evidence_id"]))
        )
    assert result["evidence"]["licensed"] is True
    assert "Data-center" not in json.dumps(result["evidence"]["content"])


async def _set_license(
    session_factory: async_sessionmaker[AsyncSession],
    org: Organization,
    evidence_id: UUID,
    *,
    license_: str,
    redistributable: bool,
) -> None:
    from quorum.domain.models import Evidence

    async with session_factory() as session:
        await set_org_context(session, org.id)
        row = (
            await session.execute(select(Evidence).where(Evidence.id == evidence_id))
        ).scalar_one()
        row.metadata_ = {}
        row.license = license_
        row.redistributable = redistributable
        await session.commit()


async def test_vendor_licensed_evidence_withheld_by_column(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    await _set_license(
        session_factory,
        org_a,
        seeded["evidence_id"],
        license_="customer_licensed:mock_vendor",
        redistributable=False,
    )
    _, raw = await issue_key(session_factory, org_a, ["evidence:read"])
    async with mcp_client(app, raw) as client:
        result = structured(
            await call_tool(client, "get_evidence", evidence_id=str(seeded["evidence_id"]))
        )
    assert result["evidence"]["licensed"] is True
    assert "Data-center" not in json.dumps(result["evidence"]["content"])


async def test_own_upload_evidence_returned_to_own_org(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    await _set_license(
        session_factory,
        org_a,
        seeded["evidence_id"],
        license_="customer_upload",
        redistributable=False,
    )
    _, raw = await issue_key(session_factory, org_a, ["evidence:read"])
    async with mcp_client(app, raw) as client:
        result = structured(
            await call_tool(client, "get_evidence", evidence_id=str(seeded["evidence_id"]))
        )
    assert result["evidence"]["licensed"] is False
    assert "Data-center" in json.dumps(result["evidence"]["content"])


async def test_get_thesis_and_decision_return_p_outperform_from_decision(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    from quorum.domain.models import Decision

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        decision = (
            await session.execute(select(Decision).where(Decision.id == seeded["decision_id"]))
        ).scalar_one()
        decision.p_outperform = 0.62
        decision.p_outperform_flags = []
        await session.commit()
    _, raw = await issue_key(session_factory, org_a, ["runs:read", "journal:read"])
    async with mcp_client(app, raw) as client:
        thesis = structured(await call_tool(client, "get_thesis", run_id=str(seeded["run_id"])))
        detail = structured(
            await call_tool(client, "get_decision", decision_id=str(seeded["decision_id"]))
        )
    assert thesis["p_outperform"] == pytest.approx(0.62)
    assert json.dumps(detail).count("0.62") >= 1
