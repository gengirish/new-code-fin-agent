import math
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import NewsArticle, PriceSeries, SecFiling, SocialPost, Ticker

# Outcome measurement horizons — keep in sync with memory_service.HORIZON_DELTAS.
# Postgres float8 accepts NaN and ±Infinity, and NaN = NaN is true there, so these
# literals filter them out. Rows ingested before the D1 fix may still hold them.
_NON_FINITE = (float("nan"), float("inf"), float("-inf"))


def _real_close() -> ColumnElement[bool]:
    return and_(PriceSeries.close.isnot(None), PriceSeries.close.not_in(_NON_FINITE))


OUTCOME_HORIZON_DAYS: dict[str, int] = {
    "1w": 7,
    "1m": 30,
    "3m": 90,
}


class MarketDataRepository:
    async def bulk_insert_price_series(
        self,
        session: AsyncSession,
        rows: list[dict],
    ) -> int:
        if not rows:
            return 0
        objects = [self._price_series_from_dict(row) for row in rows]
        session.add_all(objects)
        await session.flush()
        return len(objects)

    async def bulk_insert_sec_filings(
        self,
        session: AsyncSession,
        rows: list[dict],
    ) -> int:
        if not rows:
            return 0
        params = [self._sec_filing_values(row) for row in rows]
        stmt = insert(SecFiling.__table__).on_conflict_do_nothing(index_elements=["accession_no"])
        result = await session.execute(stmt, params)
        await session.flush()
        return result.rowcount or len(params)

    async def bulk_insert_news(
        self,
        session: AsyncSession,
        rows: list[dict],
    ) -> int:
        if not rows:
            return 0
        params = [self._news_values(row) for row in rows]
        stmt = insert(NewsArticle.__table__).on_conflict_do_nothing(index_elements=["url"])
        result = await session.execute(stmt, params)
        await session.flush()
        return result.rowcount or len(params)

    async def bulk_insert_social(
        self,
        session: AsyncSession,
        rows: list[dict],
    ) -> int:
        if not rows:
            return 0
        params = [self._social_values(row) for row in rows]
        stmt = insert(SocialPost.__table__).on_conflict_do_nothing(
            constraint="uq_social_posts_platform_post_id"
        )
        result = await session.execute(stmt, params)
        await session.flush()
        return result.rowcount or len(params)

    async def get_close_on_or_after(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        as_of: date,
    ) -> float | None:
        """Return close price on or after ``as_of`` for the ticker."""
        result = await session.execute(
            select(PriceSeries.close)
            .join(Ticker, PriceSeries.ticker_id == Ticker.id)
            .where(
                PriceSeries.org_id == org_id,
                Ticker.symbol == ticker_symbol.upper(),
                PriceSeries.date >= as_of,
                _real_close(),
            )
            .order_by(PriceSeries.date.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_close_on_or_before(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        as_of: date,
    ) -> float | None:
        """Return close price on or before ``as_of`` for the ticker."""
        result = await session.execute(
            select(PriceSeries.close)
            .join(Ticker, PriceSeries.ticker_id == Ticker.id)
            .where(
                PriceSeries.org_id == org_id,
                Ticker.symbol == ticker_symbol.upper(),
                PriceSeries.date <= as_of,
                _real_close(),
            )
            .order_by(PriceSeries.date.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def has_price_data(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
    ) -> bool:
        """True when at least one close price exists for the ticker."""
        result = await session.execute(
            select(PriceSeries.id)
            .join(Ticker, PriceSeries.ticker_id == Ticker.id)
            .where(
                PriceSeries.org_id == org_id,
                Ticker.symbol == ticker_symbol.upper(),
                _real_close(),
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def get_price_series(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        start_date: date,
        end_date: date,
    ) -> list[PriceSeries]:
        """Return OHLCV rows in ``[start_date, end_date]`` ordered by date ascending."""
        result = await session.execute(
            select(PriceSeries)
            .join(Ticker, PriceSeries.ticker_id == Ticker.id)
            .where(
                PriceSeries.org_id == org_id,
                Ticker.symbol == ticker_symbol.upper(),
                PriceSeries.date >= start_date,
                PriceSeries.date <= end_date,
            )
            .order_by(PriceSeries.date.asc())
        )
        return list(result.scalars().all())

    async def upsert_price_series(
        self,
        session: AsyncSession,
        rows: list[dict],
    ) -> int:
        """Insert price rows, skipping dates that already exist for the same ticker."""
        if not rows:
            return 0

        org_id = rows[0]["org_id"]
        ticker_id = rows[0]["ticker_id"]
        dates = {self._coerce_date(row["date"]) for row in rows}
        existing = await session.execute(
            select(PriceSeries.date).where(
                PriceSeries.org_id == org_id,
                PriceSeries.ticker_id == ticker_id,
                PriceSeries.date.in_(dates),
            )
        )
        existing_dates = set(existing.scalars().all())
        new_rows = [row for row in rows if self._coerce_date(row["date"]) not in existing_dates]
        if not new_rows:
            return 0

        objects = [self._price_series_from_dict(row) for row in new_rows]
        session.add_all(objects)
        await session.flush()
        return len(objects)

    async def compute_return(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        start_date: date,
        end_date: date,
    ) -> float | None:
        start_close = await self.get_close_on_or_after(session, org_id, ticker_symbol, start_date)
        end_close = await self.get_close_on_or_before(session, org_id, ticker_symbol, end_date)
        if start_close is None or end_close is None or start_close == 0:
            return None
        result = (end_close - start_close) / start_close
        return result if math.isfinite(result) else None

    async def compute_horizon_return(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        decided_date: date,
        horizon: str,
    ) -> tuple[float | None, date, date]:
        """Compute return for a flywheel horizon window (1w, 1m, 3m)."""
        days = OUTCOME_HORIZON_DAYS.get(horizon)
        if days is None:
            msg = f"Unsupported outcome horizon: {horizon}"
            raise ValueError(msg)
        end_date = decided_date + timedelta(days=days)
        realized = await self.compute_return(session, org_id, ticker_symbol, decided_date, end_date)
        return realized, decided_date, end_date

    def _price_series_from_dict(self, row: dict) -> PriceSeries:
        return PriceSeries(
            org_id=row["org_id"],
            ticker_id=row["ticker_id"],
            date=self._coerce_date(row["date"]),
            open=row.get("open"),
            high=row.get("high"),
            low=row.get("low"),
            close=row.get("close"),
            volume=row.get("volume"),
        )

    def _sec_filing_values(self, row: dict) -> dict:
        return {
            "org_id": row["org_id"],
            "ticker_symbol": str(row["ticker_symbol"]).upper(),
            "form_type": row["form_type"],
            "filed_at": self._coerce_datetime(row.get("filed_at")),
            "accession_no": row["accession_no"],
            "url": row.get("url"),
            "raw_metadata": row.get("raw_metadata") or row.get("metadata") or {},
        }

    def _news_values(self, row: dict) -> dict:
        return {
            "org_id": row["org_id"],
            "ticker_symbol": self._optional_symbol(row.get("ticker_symbol")),
            "title": row["title"],
            "url": row["url"],
            "published_at": self._coerce_datetime(row.get("published_at")),
            "source_name": row.get("source_name") or row.get("source"),
            "summary": row.get("summary") or row.get("content"),
        }

    def _social_values(self, row: dict) -> dict:
        return {
            "org_id": row["org_id"],
            "ticker_symbol": str(row["ticker_symbol"]).upper(),
            "platform": row["platform"],
            "post_id": row["post_id"],
            "content": row.get("content"),
            "posted_at": self._coerce_datetime(row.get("posted_at")),
            "metadata": row.get("metadata") or {},
        }

    @staticmethod
    def _coerce_date(value: date | datetime | str) -> date:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, datetime):
            return value.date()
        return datetime.fromisoformat(str(value)).date()

    @staticmethod
    def _coerce_datetime(value: date | datetime | str | None) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, datetime.min.time())
        text = str(value).strip()
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            pass
        try:
            return parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError) as exc:
            msg = f"Unparseable datetime: {value!r}"
            raise ValueError(msg) from exc

    @staticmethod
    def _optional_symbol(value: str | None) -> str | None:
        if value is None:
            return None
        return str(value).upper()
