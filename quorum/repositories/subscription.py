from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Subscription


class SubscriptionRepository:
    async def get_by_org(self, session: AsyncSession, org_id: UUID) -> Subscription | None:
        result = await session.execute(select(Subscription).where(Subscription.org_id == org_id))
        return result.scalar_one_or_none()

    async def upsert(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        plan: str,
        status: str,
        stripe_customer_id: str | None = None,
        stripe_subscription_id: str | None = None,
        current_period_end: datetime | None = None,
    ) -> Subscription:
        existing = await self.get_by_org(session, org_id)
        if existing is not None:
            existing.plan = plan
            existing.status = status
            existing.stripe_customer_id = stripe_customer_id
            existing.stripe_subscription_id = stripe_subscription_id
            if current_period_end is not None:
                existing.current_period_end = current_period_end
            await session.flush()
            return existing

        row = Subscription(
            org_id=org_id,
            plan=plan,
            status=status,
            stripe_customer_id=stripe_customer_id,
            stripe_subscription_id=stripe_subscription_id,
            current_period_end=current_period_end,
        )
        session.add(row)
        await session.flush()
        return row
