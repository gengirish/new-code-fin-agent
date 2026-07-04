from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import Ticker


class TickerRepository:
    async def upsert(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        symbol: str,
        company_name: str | None = None,
        exchange: str | None = None,
    ) -> Ticker:
        normalized = symbol.upper().strip()
        existing = await self.get_by_symbol(session, org_id=org_id, symbol=normalized)
        if existing is not None:
            if company_name is not None:
                existing.company_name = company_name
            if exchange is not None:
                existing.exchange = exchange
            await session.flush()
            return existing

        ticker = Ticker(
            org_id=org_id,
            symbol=normalized,
            company_name=company_name,
            exchange=exchange,
        )
        session.add(ticker)
        await session.flush()
        return ticker

    async def get_by_symbol(
        self, session: AsyncSession, *, org_id: UUID, symbol: str
    ) -> Ticker | None:
        result = await session.execute(
            select(Ticker).where(
                Ticker.org_id == org_id,
                Ticker.symbol == symbol.upper().strip(),
            )
        )
        return result.scalar_one_or_none()
