from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.models import ResearchDocument


class ResearchDocumentRepository:
    async def create(self, session: AsyncSession, document: ResearchDocument) -> ResearchDocument:
        session.add(document)
        await session.flush()
        return document

    async def get_by_id(
        self, session: AsyncSession, org_id: UUID, document_id: UUID
    ) -> ResearchDocument | None:
        result = await session.execute(
            select(ResearchDocument).where(
                ResearchDocument.id == document_id, ResearchDocument.org_id == org_id
            )
        )
        return result.scalar_one_or_none()

    async def get_active_by_sha256(
        self, session: AsyncSession, org_id: UUID, sha256: str
    ) -> ResearchDocument | None:
        result = await session.execute(
            select(ResearchDocument).where(
                ResearchDocument.org_id == org_id,
                ResearchDocument.sha256 == sha256,
                ResearchDocument.deleted_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def list_active(
        self, session: AsyncSession, org_id: UUID, *, limit: int = 200
    ) -> list[ResearchDocument]:
        result = await session.execute(
            select(ResearchDocument)
            .where(ResearchDocument.org_id == org_id, ResearchDocument.deleted_at.is_(None))
            .order_by(ResearchDocument.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def set_status(
        self,
        session: AsyncSession,
        document: ResearchDocument,
        status: str,
        *,
        error_message: str | None = None,
        page_count: int | None = None,
        chunk_count: int | None = None,
    ) -> ResearchDocument:
        document.status = status
        document.error_message = error_message
        if page_count is not None:
            document.page_count = page_count
        if chunk_count is not None:
            document.chunk_count = chunk_count
        await session.flush()
        return document

    async def soft_delete(
        self, session: AsyncSession, document: ResearchDocument
    ) -> ResearchDocument:
        document.deleted_at = datetime.now(UTC)
        document.status = "deleted"
        await session.flush()
        return document
