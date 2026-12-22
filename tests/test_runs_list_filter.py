"""QA D5/D12: the runs list can hide failed runs, and says what each count counts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

pytestmark = pytest.mark.integration

RUNS = "/api/v1/analysis/runs"


async def _seed(session_factory: Any, org_id: UUID) -> None:
    from quorum.domain.models import AnalysisRun
    from quorum.infra.db import set_org_context

    base = datetime(2026, 12, 9, 2, 0, tzinfo=UTC)
    statuses = ["completed", "failed", "failed", "awaiting_review", "failed", "completed"]
    async with session_factory() as session:
        await set_org_context(session, org_id)
        for i, status in enumerate(statuses):
            session.add(
                AnalysisRun(
                    org_id=org_id,
                    ticker_symbol=f"T{i}",
                    status=status,
                    prompt_version="v1",
                    started_at=base + timedelta(minutes=i),
                    error_message="Error code: 403 Forbidden" if status == "failed" else None,
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_hide_failed_filters_rows_and_paginates_without_deleting(
    async_client: Any,
    session_factory: Any,
    org_a: Any,
    user_a: Any,
    user_a_clerk_sub: UUID,
    membership_a: Any,
) -> None:
    from quorum.domain.enums import Role

    from tests.conftest import dev_auth_header

    await _seed(session_factory, org_a.id)
    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)

    everything = (await async_client.get(RUNS, headers=headers)).json()
    assert everything["total"] == 6
    assert everything["status_counts"] == {"completed": 2, "failed": 3, "awaiting_review": 1}

    page1 = (
        await async_client.get(
            RUNS, params={"include_failed": "false", "limit": 2}, headers=headers
        )
    ).json()
    assert page1["total"] == 3
    assert [r["status"] for r in page1["items"]] == ["completed", "awaiting_review"]
    # Counts still cover every row: failed runs are hidden, not gone.
    assert page1["status_counts"]["failed"] == 3

    page2 = (
        await async_client.get(
            RUNS, params={"include_failed": "false", "limit": 2, "offset": 2}, headers=headers
        )
    ).json()
    assert [r["ticker_symbol"] for r in page2["items"]] == ["T0"]
