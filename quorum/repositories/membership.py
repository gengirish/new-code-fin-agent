from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.enums import Role
from quorum.domain.models import Membership, User


class MembershipRepository:
    async def get_for_user_org(
        self,
        session: AsyncSession,
        *,
        user_id: UUID,
        org_id: UUID,
    ) -> Membership | None:
        result = await session.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_org_members(self, session: AsyncSession, org_id: UUID) -> list[Membership]:
        result = await session.execute(
            select(Membership).where(Membership.org_id == org_id).order_by(Membership.created_at)
        )
        return list(result.scalars().all())

    async def list_org_members_with_users(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> list[tuple[Membership, User]]:
        result = await session.execute(
            select(Membership, User)
            .join(User, Membership.user_id == User.id)
            .where(Membership.org_id == org_id)
            .order_by(Membership.created_at)
        )
        return list(result.all())

    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        user_id: UUID,
        role: Role,
    ) -> Membership:
        membership = Membership(org_id=org_id, user_id=user_id, role=role)
        session.add(membership)
        await session.flush()
        return membership
