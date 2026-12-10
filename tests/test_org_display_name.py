"""QA D12: the org display name follows Clerk, never a stale placeholder."""

from __future__ import annotations

from uuid import uuid4

import pytest
from quorum.infra.db import set_org_context
from quorum.repositories.organization import OrganizationRepository
from quorum.services.auth_service import AuthService, ClerkOrgClaims
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.integration


def _claims(clerk_org_id: str, name: str | None) -> ClerkOrgClaims:
    return ClerkOrgClaims(clerk_org_id=clerk_org_id, name=name, slug=None, role="admin")


@pytest.mark.asyncio
async def test_placeholder_name_is_replaced_by_clerk_name(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    clerk_org_id = f"org_{uuid4().hex[:16]}"
    service = AuthService()

    # First provisioning call carries no name (a bare session token): placeholder.
    async with session_factory() as session:
        org = await service._get_or_create_clerk_org(session, _claims(clerk_org_id, None))
        await session.commit()
        org_id = org.id
    assert org.name == f"Organization {clerk_org_id[-8:]}"

    # A later sync sends the Clerk org name: the stored name follows it.
    async with session_factory() as session:
        await service._get_or_create_clerk_org(
            session, _claims(clerk_org_id, None), name="fin-org-01"
        )
        await session.commit()

    # A call without a name never reverts it to the placeholder.
    async with session_factory() as session:
        await service._get_or_create_clerk_org(session, _claims(clerk_org_id, None), name=None)
        await session.commit()

    async with session_factory() as session:
        await set_org_context(session, org_id)
        stored = await OrganizationRepository().get_by_id(session, org_id)
        assert stored is not None
        assert stored.name == "fin-org-01"
