"""Watchlist API integration tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import set_org_context
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

pytestmark = pytest.mark.integration

WATCHLISTS_PATH = "/api/v1/watchlists"


@pytest.mark.asyncio
async def test_create_and_list_watchlist(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    create_response = await async_client.post(
        WATCHLISTS_PATH,
        json={"name": "Core Holdings"},
        headers=headers,
    )
    assert create_response.status_code == 201
    body = create_response.json()
    assert body["name"] == "Core Holdings"
    watchlist_id = body["id"]

    list_response = await async_client.get(WATCHLISTS_PATH, headers=headers)
    assert list_response.status_code == 200
    watchlists = list_response.json()
    assert any(w["id"] == watchlist_id for w in watchlists)


@pytest.mark.asyncio
async def test_add_and_remove_watchlist_ticker(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    create_response = await async_client.post(
        WATCHLISTS_PATH,
        json={"name": "Tech Watch"},
        headers=headers,
    )
    assert create_response.status_code == 201
    watchlist_id = create_response.json()["id"]

    add_response = await async_client.post(
        f"{WATCHLISTS_PATH}/{watchlist_id}/items",
        json={"ticker": "msft"},
        headers=headers,
    )
    assert add_response.status_code == 201
    item = add_response.json()
    assert item["ticker_symbol"] == "MSFT"

    items_response = await async_client.get(
        f"{WATCHLISTS_PATH}/{watchlist_id}/items",
        headers=headers,
    )
    assert items_response.status_code == 200
    assert len(items_response.json()) == 1

    delete_response = await async_client.delete(
        f"{WATCHLISTS_PATH}/{watchlist_id}/items/{item['id']}",
        headers=headers,
    )
    assert delete_response.status_code == 204


@pytest.mark.asyncio
async def test_list_and_acknowledge_alerts(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from quorum.domain.enums import AlertType
    from quorum.domain.models import AlertEvent, AnalysisRun, Watchlist, WatchlistItem

    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        run = AnalysisRun(
            org_id=org_a.id,
            ticker_symbol="AAPL",
            status="completed",
            mode="stub",
            prompt_version="test",
        )
        session.add(run)
        await session.flush()
        watchlist = Watchlist(org_id=org_a.id, name="Alerts Test", created_by=user_a.id)
        session.add(watchlist)
        await session.flush()
        item = WatchlistItem(
            org_id=org_a.id,
            watchlist_id=watchlist.id,
            ticker_symbol="AAPL",
        )
        session.add(item)
        await session.flush()
        alert = AlertEvent(
            org_id=org_a.id,
            watchlist_item_id=item.id,
            analysis_run_id=run.id,
            alert_type=AlertType.THESIS_CHANGED,
            message="Thesis changed for AAPL",
        )
        session.add(alert)
        await session.commit()
        alert_id = alert.id

    list_response = await async_client.get(f"{WATCHLISTS_PATH}/alerts", headers=headers)
    assert list_response.status_code == 200
    alerts = list_response.json()
    assert len(alerts) == 1
    assert alerts[0]["id"] == str(alert_id)
    assert alerts[0]["message"] == "Thesis changed for AAPL"

    ack_response = await async_client.post(
        f"{WATCHLISTS_PATH}/alerts/{alert_id}/acknowledge",
        headers=headers,
    )
    assert ack_response.status_code == 200
    assert ack_response.json()["acknowledged_at"] is not None


@pytest.mark.asyncio
async def test_viewer_cannot_create_watchlist(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    viewer_clerk_sub = uuid4()
    async with session_factory() as session:
        viewer = User(
            email=f"viewer-{uuid4().hex[:8]}@test.quorum",
            full_name="Viewer User",
            clerk_user_id=str(viewer_clerk_sub),
        )
        session.add(viewer)
        await session.flush()
        await set_org_context(session, org_a.id)
        session.add(Membership(org_id=org_a.id, user_id=viewer.id, role=Role.VIEWER))
        await session.commit()

    headers = dev_auth_header(org_a.id, Role.VIEWER, viewer.email, user_id=viewer_clerk_sub)
    response = await async_client.post(
        WATCHLISTS_PATH,
        json={"name": "Blocked"},
        headers=headers,
    )
    assert response.status_code == 403
