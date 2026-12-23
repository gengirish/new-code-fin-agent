from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Watchlist, WatchlistItem


class WatchlistRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        name: str,
        created_by: UUID | None = None,
    ) -> Watchlist:
        row = Watchlist(org_id=org_id, name=name, created_by=created_by)
        session.add(row)
        await session.flush()
        return row

    async def get_by_id(
        self, session: AsyncSession, watchlist_id: UUID, *, org_id: UUID
    ) -> Watchlist | None:
        result = await session.execute(
            select(Watchlist).where(Watchlist.id == watchlist_id, Watchlist.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Watchlist]:
        result = await session.execute(
            select(Watchlist)
            .where(Watchlist.org_id == org_id)
            .order_by(Watchlist.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def list_all_for_org(self, session: AsyncSession, org_id: UUID) -> list[Watchlist]:
        """Every watchlist for the org, oldest first, unpaginated (data export)."""
        result = await session.execute(
            select(Watchlist).where(Watchlist.org_id == org_id).order_by(Watchlist.created_at)
        )
        return list(result.scalars().all())

    async def delete(self, session: AsyncSession, watchlist_id: UUID, *, org_id: UUID) -> bool:
        row = await self.get_by_id(session, watchlist_id, org_id=org_id)
        if row is None:
            return False
        await session.delete(row)
        await session.flush()
        return True

    async def add_item(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        watchlist_id: UUID,
        ticker_symbol: str,
    ) -> WatchlistItem:
        row = WatchlistItem(
            org_id=org_id,
            watchlist_id=watchlist_id,
            ticker_symbol=ticker_symbol.upper(),
        )
        session.add(row)
        await session.flush()
        return row

    async def remove_item(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        watchlist_id: UUID,
        item_id: UUID,
    ) -> bool:
        result = await session.execute(
            select(WatchlistItem).where(
                WatchlistItem.id == item_id,
                WatchlistItem.org_id == org_id,
                WatchlistItem.watchlist_id == watchlist_id,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            return False
        await session.delete(row)
        await session.flush()
        return True

    async def get_item_by_id(
        self, session: AsyncSession, item_id: UUID, *, org_id: UUID
    ) -> WatchlistItem | None:
        result = await session.execute(
            select(WatchlistItem).where(WatchlistItem.id == item_id, WatchlistItem.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_items_for_org(self, session: AsyncSession, org_id: UUID) -> list[WatchlistItem]:
        result = await session.execute(
            select(WatchlistItem)
            .where(WatchlistItem.org_id == org_id)
            .order_by(WatchlistItem.added_at.desc())
        )
        return list(result.scalars().all())

    async def list_items_by_watchlist(
        self, session: AsyncSession, watchlist_id: UUID, *, org_id: UUID
    ) -> list[WatchlistItem]:
        result = await session.execute(
            select(WatchlistItem)
            .where(WatchlistItem.watchlist_id == watchlist_id, WatchlistItem.org_id == org_id)
            .order_by(WatchlistItem.ticker_symbol)
        )
        return list(result.scalars().all())
