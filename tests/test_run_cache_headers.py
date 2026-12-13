"""QA D8: finished runs' claims and timeline may be cached privately; live ones not."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

pytestmark = pytest.mark.integration

RUNS = "/api/v1/analysis/runs"


async def _run(session_factory: Any, org_id: UUID, status: str) -> UUID:
    from quorum.domain.models import AnalysisRun
    from quorum.infra.db import set_org_context

    async with session_factory() as session:
        await set_org_context(session, org_id)
        run = AnalysisRun(org_id=org_id, ticker_symbol="MSFT", status=status, prompt_version="v1")
        session.add(run)
        await session.commit()
        return run.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "cached"),
    [("completed", True), ("failed", True), ("awaiting_review", False), ("running", False)],
)
async def test_cache_headers_follow_run_status(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
    status: str,
    cached: bool,
) -> None:
    from quorum.domain.enums import Role

    from tests.conftest import dev_auth_header

    run_id = await _run(session_factory, org_a.id, status)
    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    for suffix in ("claims", "timeline"):
        resp = await async_client.get(f"{RUNS}/{run_id}/{suffix}", headers=headers)
        assert resp.status_code == 200
        if cached:
            assert resp.headers["cache-control"] == "private, max-age=300"
            assert "Authorization" in resp.headers["vary"]
        else:
            assert "max-age" not in resp.headers.get("cache-control", "")
