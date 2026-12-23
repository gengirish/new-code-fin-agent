"""Watchlist CRUD and ticker membership."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Watchlist, WatchlistItem
from quorum.infra.db import set_org_context
from quorum.repositories.watchlist import WatchlistRepository


class WatchlistService:
    def __init__(self, repo: WatchlistRepository | None = None) -> None:
        self._repo = repo or WatchlistRepository()

    async def create_watchlist(
        self,
        session: AsyncSession,
        org_id: UUID,
        name: str,
        *,
        created_by: UUID | None = None,
    ) -> Watchlist:
        await set_org_context(session, org_id)
        return await self._repo.create(
            session,
            org_id=org_id,
            name=name.strip(),
            created_by=created_by,
        )

    async def list_watchlists(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Watchlist]:
        await set_org_context(session, org_id)
        return await self._repo.list_for_org(session, org_id, limit=limit, offset=offset)

    async def get_watchlist(
        self,
        session: AsyncSession,
        org_id: UUID,
        watchlist_id: UUID,
    ) -> Watchlist | None:
        await set_org_context(session, org_id)
        row = await self._repo.get_by_id(session, watchlist_id, org_id=org_id)
        if row is None or row.org_id != org_id:
            return None
        return row

    async def delete_watchlist(
        self,
        session: AsyncSession,
        org_id: UUID,
        watchlist_id: UUID,
    ) -> bool:
        await set_org_context(session, org_id)
        row = await self._repo.get_by_id(session, watchlist_id, org_id=org_id)
        if row is None or row.org_id != org_id:
            return False
        return await self._repo.delete(session, watchlist_id, org_id=org_id)

    async def list_items(
        self,
        session: AsyncSession,
        org_id: UUID,
        watchlist_id: UUID,
    ) -> list[WatchlistItem]:
        await set_org_context(session, org_id)
        watchlist = await self._repo.get_by_id(session, watchlist_id, org_id=org_id)
        if watchlist is None or watchlist.org_id != org_id:
            return []
        return await self._repo.list_items_by_watchlist(session, watchlist_id, org_id=org_id)

    async def add_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        watchlist_id: UUID,
        ticker: str,
    ) -> WatchlistItem | None:
        await set_org_context(session, org_id)
        watchlist = await self._repo.get_by_id(session, watchlist_id, org_id=org_id)
        if watchlist is None or watchlist.org_id != org_id:
            return None
        return await self._repo.add_item(
            session,
            org_id=org_id,
            watchlist_id=watchlist_id,
            ticker_symbol=ticker,
        )

    async def remove_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        watchlist_id: UUID,
        item_id: UUID,
    ) -> bool:
        await set_org_context(session, org_id)
        watchlist = await self._repo.get_by_id(session, watchlist_id, org_id=org_id)
        if watchlist is None or watchlist.org_id != org_id:
            return False
        return await self._repo.remove_item(
            session, watchlist_id=watchlist_id, item_id=item_id, org_id=org_id
        )

    async def list_all_items_for_org(
        self,
        session: AsyncSession,
        org_id: UUID,
    ) -> list[WatchlistItem]:
        await set_org_context(session, org_id)
        return await self._repo.list_items_for_org(session, org_id)
