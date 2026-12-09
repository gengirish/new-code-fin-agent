"""Customer research uploads: store, extract to cited evidence, list, soft-delete.

Upload is cheap (validate, hash, store bytes, insert a ``pending`` row); extraction and
embedding run in the worker (``process_document_task``). Evidence rows made from an
upload carry ``license='customer_upload'`` and ``redistributable=False``, so shared
reports show the citation but never the span text.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import (
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from quorum.domain.models import Evidence, ResearchDocument
from quorum.infra.db import set_org_context
from quorum.infra.storage import StorageClient, get_storage_client
from quorum.ingestion.documents import (
    EXTENSION_CONTENT_TYPES,
    DocumentExtractionError,
    chunk_pages,
    extract_pages,
    resolve_content_type,
)
from quorum.repositories.evidence import EvidenceRepository
from quorum.repositories.research_document import ResearchDocumentRepository
from quorum.services.audit_service import AuditService
from quorum.services.embedding_service import embed_text

logger = logging.getLogger(__name__)

CUSTOMER_UPLOAD_SOURCE = "customer_upload"
MAX_TICKERS = 20
_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
_EMBED_BATCH = 8


def normalize_tickers(raw: list[str] | str | None) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else (raw or [])
    seen: dict[str, None] = {}
    for item in items:
        symbol = item.strip().upper()
        if not symbol:
            continue
        if not _TICKER_RE.match(symbol):
            raise InvalidInputError(f"Invalid ticker: {item.strip()[:32]}")
        seen[symbol] = None
    if len(seen) > MAX_TICKERS:
        raise InvalidInputError(f"At most {MAX_TICKERS} tickers per document")
    return list(seen)


def _safe_filename(filename: str) -> str:
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    return re.sub(r"[\x00-\x1f]", "", name)[:255]


class DocumentService:
    def __init__(
        self,
        *,
        document_repo: ResearchDocumentRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        audit_service: AuditService | None = None,
        storage: StorageClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._documents = document_repo or ResearchDocumentRepository()
        self._evidence = evidence_repo or EvidenceRepository()
        self._audit = audit_service or AuditService()
        self._storage = storage
        self._settings = settings or get_settings()

    @property
    def storage(self) -> StorageClient:
        return self._storage or get_storage_client()

    async def upload(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        filename: str,
        declared_content_type: str | None,
        data: bytes,
        tickers: list[str] | str | None = None,
        document_date: datetime | None = None,
        actor_user_id: UUID | None = None,
    ) -> tuple[ResearchDocument, bool]:
        """Store an upload; returns ``(document, duplicate)``.

        ``duplicate`` is True when the org already holds this exact content — the
        existing row is returned and nothing new is stored or queued.
        """
        name = _safe_filename(filename)
        if not name:
            raise InvalidInputError("Filename is required")
        content_type = resolve_content_type(name, declared_content_type)
        if content_type is None:
            allowed = ", ".join(sorted(EXTENSION_CONTENT_TYPES))
            raise UnsupportedMediaTypeError(f"Unsupported file type; allowed: {allowed}")
        if not data:
            raise InvalidInputError("File is empty")
        if len(data) > self._settings.document_max_bytes:
            limit_mb = self._settings.document_max_bytes // (1024 * 1024)
            raise PayloadTooLargeError(f"File exceeds the {limit_mb} MB limit")
        symbols = normalize_tickers(tickers)

        await set_org_context(session, org_id)
        sha256 = hashlib.sha256(data).hexdigest()
        existing = await self._documents.get_active_by_sha256(session, org_id, sha256)
        if existing is not None:
            return existing, True

        document_id = uuid4()
        key = f"documents/{org_id}/{document_id}/{name}"
        await self.storage.upload(key, data, content_type=content_type)
        document = ResearchDocument(
            id=document_id,
            org_id=org_id,
            filename=name,
            content_type=content_type,
            size_bytes=len(data),
            sha256=sha256,
            storage_key=key,
            tickers=symbols,
            document_date=document_date,
            uploaded_by=actor_user_id,
            status="pending",
        )
        try:
            await self._documents.create(session, document)
        except IntegrityError:
            # Lost a race with a concurrent identical upload.
            await session.rollback()
            await set_org_context(session, org_id)
            await self.storage.delete(key)
            winner = await self._documents.get_active_by_sha256(session, org_id, sha256)
            if winner is None:
                raise
            return winner, True
        await self._audit.record(
            session,
            org_id,
            AuditAction.DOCUMENT_UPLOADED,
            AuditResourceType.DOCUMENT,
            actor_user_id=actor_user_id,
            resource_id=document.id,
            metadata={
                "filename": name,
                "sha256": sha256,
                "size_bytes": len(data),
                "tickers": symbols,
            },
        )
        # The worker reads this row; it must be visible before the job is enqueued.
        await session.commit()
        return document, False

    async def list_documents(self, session: AsyncSession, org_id: UUID) -> list[ResearchDocument]:
        await set_org_context(session, org_id)
        return await self._documents.list_active(session, org_id)

    async def get_document(
        self, session: AsyncSession, org_id: UUID, document_id: UUID
    ) -> ResearchDocument:
        await set_org_context(session, org_id)
        document = await self._documents.get_by_id(session, org_id, document_id)
        if document is None or document.deleted_at is not None:
            raise NotFoundError("Document not found")
        return document

    async def mark_failed(
        self, session: AsyncSession, org_id: UUID, document_id: UUID, message: str
    ) -> None:
        await set_org_context(session, org_id)
        document = await self._documents.get_by_id(session, org_id, document_id)
        if document is not None:
            await self._documents.set_status(session, document, "failed", error_message=message)

    async def delete_document(
        self,
        session: AsyncSession,
        org_id: UUID,
        document_id: UUID,
        *,
        actor_user_id: UUID | None = None,
    ) -> ResearchDocument:
        """Soft-delete. Evidence cited by any claim stays so past decisions remain auditable."""
        document = await self.get_document(session, org_id, document_id)
        await self._documents.soft_delete(session, document)
        await self._evidence.delete_uncited_for_document(session, org_id, document.id)
        retained = await self._evidence.count_for_document(session, org_id, document.id)
        await self._audit.record(
            session,
            org_id,
            AuditAction.DOCUMENT_DELETED,
            AuditResourceType.DOCUMENT,
            actor_user_id=actor_user_id,
            resource_id=document.id,
            metadata={"filename": document.filename, "retained_cited_evidence": retained},
        )
        await session.commit()
        if retained == 0:
            try:
                await self.storage.delete(document.storage_key)
            except Exception:
                logger.exception("Could not delete stored object for document %s", document.id)
        return document

    async def process_document(self, session: AsyncSession, org_id: UUID, document_id: UUID) -> int:
        """Worker entry: extract, chunk, embed and persist evidence. Returns chunk count."""
        await set_org_context(session, org_id)
        document = await self._documents.get_by_id(session, org_id, document_id)
        if document is None or document.deleted_at is not None:
            return 0
        await self._documents.set_status(session, document, "processing")
        # No transaction stays open across storage, extraction and embedding calls.
        await session.commit()
        storage_key, content_type = document.storage_key, document.content_type
        try:
            data = await self.storage.download(storage_key)
            pages = await asyncio.to_thread(extract_pages, data, content_type)
            chunks = chunk_pages(pages)
            if not chunks:
                raise DocumentExtractionError("No extractable text")
            vectors: list[list[float]] = []
            for start in range(0, len(chunks), _EMBED_BATCH):
                batch = chunks[start : start + _EMBED_BATCH]
                results = await asyncio.gather(*(embed_text(c.text) for c in batch))
                vectors.extend(vector for vector, _source in results)
        except Exception as exc:
            await session.rollback()
            message = (
                str(exc)
                if isinstance(exc, DocumentExtractionError)
                else "Processing failed; please re-upload the file"
            )
            if not isinstance(exc, DocumentExtractionError):
                logger.exception("process_document failed document_id=%s", document_id)
            await self.mark_failed(session, org_id, document_id, message)
            await session.commit()
            return 0

        document = await self._documents.get_by_id(session, org_id, document_id)
        assert document is not None
        published_at = document.document_date or document.created_at
        await self._evidence.delete_uncited_for_document(session, org_id, document.id)
        rows = [
            Evidence(
                org_id=org_id,
                source_type=CUSTOMER_UPLOAD_SOURCE,
                source_ref=document.filename,
                span=chunk.span_label,
                content=chunk.text,
                metadata_={
                    "document_id": str(document.id),
                    "filename": document.filename,
                    "page": chunk.page,
                    "paragraph": chunk.paragraph,
                    "published_at": published_at.isoformat(),
                },
                embedding=vector,
                published_at=published_at,
                license=CUSTOMER_UPLOAD_SOURCE,
                redistributable=False,
                document_id=document.id,
                page=chunk.page,
                char_start=chunk.start,
                char_end=chunk.end,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self._evidence.create_batch(session, rows)
        await self._documents.set_status(
            session, document, "ready", page_count=len(pages), chunk_count=len(rows)
        )
        await session.commit()
        return len(rows)
