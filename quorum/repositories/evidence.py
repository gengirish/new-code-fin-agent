from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.evidence_time import evidence_published_at, is_known_as_of
from quorum.domain.models import ClaimEvidence, Evidence, IngestionRun, ResearchDocument


class EvidenceRepository:
    async def create_batch(self, session: AsyncSession, rows: list[Evidence]) -> list[Evidence]:
        if not rows:
            return []
        session.add_all(rows)
        await session.flush()
        return rows

    async def list_by_run(
        self, session: AsyncSession, run_id: UUID, *, org_id: UUID
    ) -> list[Evidence]:
        result = await session.execute(
            select(Evidence)
            .where(Evidence.run_id == run_id, Evidence.org_id == org_id)
            .order_by(Evidence.retrieved_at.desc())
        )
        return list(result.scalars().all())

    async def get_by_id(
        self, session: AsyncSession, evidence_id: UUID, *, org_id: UUID
    ) -> Evidence | None:
        result = await session.execute(
            select(Evidence).where(Evidence.id == evidence_id, Evidence.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def get_by_ids(
        self,
        session: AsyncSession,
        org_id: UUID,
        evidence_ids: list[UUID],
    ) -> list[Evidence]:
        if not evidence_ids:
            return []
        result = await session.execute(
            select(Evidence)
            .where(Evidence.org_id == org_id, Evidence.id.in_(evidence_ids))
            .order_by(Evidence.retrieved_at.desc())
        )
        return list(result.scalars().all())

    async def search_by_source_ref(
        self,
        session: AsyncSession,
        org_id: UUID,
        source_ref: str,
        *,
        limit: int = 50,
    ) -> list[Evidence]:
        result = await session.execute(
            select(Evidence)
            .where(Evidence.org_id == org_id, Evidence.source_ref == source_ref)
            .order_by(Evidence.retrieved_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def list_for_ticker(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker_symbol: str,
        *,
        as_of: datetime | None = None,
        limit: int = 500,
        stub_reasons: Sequence[str] | None = None,
    ) -> list[Evidence]:
        """Newest evidence for a ticker, restricted to what was known at ``as_of``.

        ``stub_reasons`` None loads stub rows (``metadata.stub``) like any other;
        otherwise only stub rows whose ``stub_reason`` is listed are loaded. The filter
        runs before ``limit``, so dropped rows do not take the places of real ones.

        ``as_of`` None (a live run) applies no point-in-time filter. Otherwise a
        dated row must be published at or before ``as_of``; an undated row is
        judged by :func:`is_known_as_of` (undated news/social withheld, anything
        else known by its fetch time). Rows ingested before ``published_at`` was
        populated fall back to the time recorded in their metadata.
        """
        symbol = ticker_symbol.upper()
        ingested = select(IngestionRun.id).where(
            IngestionRun.org_id == org_id, IngestionRun.ticker_symbol == symbol
        )
        # Customer uploads tagged with the ticker; soft-deleted documents drop out of new
        # runs (their rows stay for audit if a past decision cited them).
        uploaded = select(ResearchDocument.id).where(
            ResearchDocument.org_id == org_id,
            ResearchDocument.deleted_at.is_(None),
            ResearchDocument.status == "ready",
            ResearchDocument.tickers.any(symbol),
        )
        stmt = select(Evidence).where(
            Evidence.org_id == org_id,
            or_(Evidence.run_id.in_(ingested), Evidence.document_id.in_(uploaded)),
        )
        if stub_reasons is not None:
            # Text, not a boolean cast: a cast raises on any row that stores the flag
            # as a string, and would fail the whole query.
            is_stub = func.coalesce(Evidence.metadata_["stub"].as_string(), "false") == "true"
            stmt = stmt.where(
                or_(
                    ~is_stub,
                    Evidence.metadata_["stub_reason"].as_string().in_(list(stub_reasons)),
                )
            )
        if as_of is not None:
            stmt = stmt.where(
                or_(
                    Evidence.published_at <= as_of,
                    Evidence.published_at.is_(None),
                )
            )
        result = await session.execute(stmt.order_by(Evidence.retrieved_at.desc()).limit(limit))
        rows = list(result.scalars().all())
        if as_of is None:
            return rows
        return [
            row
            for row in rows
            if is_known_as_of(
                source_type=row.source_type,
                published_at=row.published_at
                or evidence_published_at(row.source_type, row.metadata_),
                retrieved_at=row.retrieved_at,
                as_of=as_of,
            )
        ]

    async def delete_uncited_for_document(
        self, session: AsyncSession, org_id: UUID, document_id: UUID
    ) -> int:
        """Remove a document's evidence that no claim cites; cited rows are kept for audit."""
        cited = exists().where(ClaimEvidence.evidence_id == Evidence.id)
        result = await session.execute(
            delete(Evidence).where(
                Evidence.org_id == org_id, Evidence.document_id == document_id, ~cited
            )
        )
        return result.rowcount or 0

    async def count_for_document(
        self, session: AsyncSession, org_id: UUID, document_id: UUID
    ) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(Evidence)
            .where(Evidence.org_id == org_id, Evidence.document_id == document_id)
        )
        return int(result.scalar_one())
