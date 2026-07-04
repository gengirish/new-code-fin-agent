from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Organization


class OrganizationRepository:
    async def get_by_id(self, session: AsyncSession, org_id: UUID) -> Organization | None:
        result = await session.execute(select(Organization).where(Organization.id == org_id))
        return result.scalar_one_or_none()

    async def get_by_slug(self, session: AsyncSession, slug: str) -> Organization | None:
        result = await session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def create(
        self,
        session: AsyncSession,
        *,
        name: str,
        slug: str,
    ) -> Organization:
        org = Organization(name=name, slug=slug)
        session.add(org)
        await session.flush()
        return org
