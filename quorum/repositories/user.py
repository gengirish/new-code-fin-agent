from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import User


class UserRepository:
    async def get_by_clerk_id(self, session: AsyncSession, clerk_id: str) -> User | None:
        result = await session.execute(select(User).where(User.clerk_user_id == clerk_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, session: AsyncSession, email: str) -> User | None:
        result = await session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def create(
        self,
        session: AsyncSession,
        *,
        clerk_id: str,
        email: str,
        full_name: str,
    ) -> User:
        user = User(clerk_user_id=clerk_id, email=email, full_name=full_name)
        session.add(user)
        await session.flush()
        return user
