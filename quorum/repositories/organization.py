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

    async def get_by_clerk_org_id(
        self, session: AsyncSession, clerk_org_id: str
    ) -> Organization | None:
        result = await session.execute(
            select(Organization).where(Organization.settings["clerk_org_id"].astext == clerk_org_id)
        )
        return result.scalar_one_or_none()

    async def list_active_ids(self, session: AsyncSession) -> list[UUID]:
        result = await session.execute(
            select(Organization.id).where(Organization.is_active.is_(True))
        )
        return list(result.scalars().all())

    async def create(
        self,
        session: AsyncSession,
        *,
        name: str,
        slug: str,
        settings: dict | None = None,
    ) -> Organization:
        org = Organization(name=name, slug=slug, settings=settings or {})
        session.add(org)
        await session.flush()
        return org

    async def rename(self, session: AsyncSession, org: Organization, name: str) -> Organization:
        org.name = name[:255]
        await session.flush()
        return org
