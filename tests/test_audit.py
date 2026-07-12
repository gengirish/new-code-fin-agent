"""Audit service and instrumentation tests."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from quorum.domain.enums import AuditAction, AuditResourceType, Role
from quorum.domain.models import Organization
from quorum.infra.db import set_org_context
from quorum.infra.request_context import set_request_id
from quorum.services.audit_service import AuditService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

AUDIT_LOG_PATH = "/api/v1/admin/audit-log"
KEYS_PATH = "/api/v1/keys"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_audit_service_records_with_request_id(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    set_request_id("req-test-123")
    service = AuditService()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        entry = await service.record(
            session,
            org_a.id,
            AuditAction.DATA_EXPORT,
            AuditResourceType.ORGANIZATION,
            resource_id=org_a.id,
            metadata={"format": "json"},
        )
        await session.commit()

    assert entry.action == AuditAction.DATA_EXPORT
    assert entry.metadata_["request_id"] == "req-test-123"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_api_key_create_writes_audit_log(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a_clerk_sub,
    membership_a,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        "admin@test.quorum",
        user_id=user_a_clerk_sub,
    )
    response = await async_client.post(
        KEYS_PATH,
        headers=headers,
        json={"name": "ci-key", "scopes": ["read"]},
    )
    assert response.status_code == 201

    audit_response = await async_client.get(AUDIT_LOG_PATH, headers=headers)
    assert audit_response.status_code == 200
    body = audit_response.json()
    assert any(
        row["action"] == AuditAction.API_KEY_CREATED and row["metadata"].get("name") == "ci-key"
        for row in body
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_audit_log_action_filter(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a_clerk_sub,
    membership_a,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        "admin@test.quorum",
        user_id=user_a_clerk_sub,
    )
    await async_client.post(
        KEYS_PATH,
        headers=headers,
        json={"name": "filter-key", "scopes": ["read"]},
    )

    filtered = await async_client.get(
        f"{AUDIT_LOG_PATH}?action={AuditAction.API_KEY_CREATED}",
        headers=headers,
    )
    assert filtered.status_code == 200
    rows = filtered.json()
    assert rows
    assert all(row["action"] == AuditAction.API_KEY_CREATED for row in rows)
