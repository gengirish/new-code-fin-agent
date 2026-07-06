"""Admin API RBAC and endpoint tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import AuditLog, Membership, Organization, User
from quorum.infra.db import set_org_context
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

MEMBERS_PATH = "/api/v1/admin/members"
AUDIT_LOG_PATH = "/api/v1/admin/audit-log"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_admin_can_list_members(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )
    response = await async_client.get(MEMBERS_PATH, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert len(body) >= 1
    member = next(row for row in body if row["user_id"] == str(user_a.id))
    assert member["email"] == user_a.email
    assert member["role"] == Role.ADMIN


@pytest.mark.integration
@pytest.mark.asyncio
async def test_admin_can_list_audit_log(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        session.add(
            AuditLog(
                org_id=org_a.id,
                actor_user_id=user_a.id,
                action="api_key_created",
                resource_type="api_key",
                metadata_={"name": "test-key"},
            )
        )
        await session.commit()

    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )
    response = await async_client.get(AUDIT_LOG_PATH, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert len(body) >= 1
    assert any(entry["action"] == "api_key_created" for entry in body)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_viewer_cannot_access_admin_members(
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
        await session.refresh(viewer)

    headers = dev_auth_header(
        org_a.id,
        Role.VIEWER,
        viewer.email,
        user_id=viewer_clerk_sub,
    )

    members_response = await async_client.get(MEMBERS_PATH, headers=headers)
    audit_response = await async_client.get(AUDIT_LOG_PATH, headers=headers)

    assert members_response.status_code == 403
    assert audit_response.status_code == 403


@pytest.mark.integration
@pytest.mark.asyncio
async def test_analyst_cannot_access_admin_audit_log(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    analyst_clerk_sub = uuid4()
    async with session_factory() as session:
        analyst = User(
            email=f"analyst-{uuid4().hex[:8]}@test.quorum",
            full_name="Analyst User",
            clerk_user_id=str(analyst_clerk_sub),
        )
        session.add(analyst)
        await session.flush()
        await set_org_context(session, org_a.id)
        session.add(Membership(org_id=org_a.id, user_id=analyst.id, role=Role.ANALYST))
        await session.commit()
        await session.refresh(analyst)

    headers = dev_auth_header(
        org_a.id,
        Role.ANALYST,
        analyst.email,
        user_id=analyst_clerk_sub,
    )
    response = await async_client.get(AUDIT_LOG_PATH, headers=headers)

    assert response.status_code == 403
