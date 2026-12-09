"""Customer research uploads: extraction, evidence spans, RLS, as-of, redaction, deletion."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from quorum.config import get_settings
from quorum.domain.enums import Role
from quorum.domain.models import (
    AnalysisRun,
    AuditLog,
    Claim,
    ClaimEvidence,
    Evidence,
    Organization,
    Report,
    ResearchDocument,
)
from quorum.infra.db import set_org_context
from quorum.infra.storage import get_storage_client
from quorum.ingestion.documents import (
    DOCX,
    PDF,
    Page,
    chunk_pages,
    extract_pages,
    resolve_content_type,
)
from quorum.repositories.evidence import EvidenceRepository
from quorum.services.document_service import DocumentService
from quorum.services.report_service import ReportService, _evidence_list
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

PARA_1 = (
    "Acme Corp raised FY26 guidance on strong data center demand, with management citing "
    "backlog coverage through the first half of next year and improving gross margin."
)
PARA_2 = (
    "Channel checks suggest pricing remains firm; the expert we spoke to expects no "
    "meaningful discounting before the next product cycle and sees capacity as the limiter."
)
NOTE = f"{PARA_1}\n\n{PARA_2}\n"


@pytest.fixture(autouse=True)
def _stub_storage_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.setenv("STORAGE_STUB_DIR", str(tmp_path / "storage"))
    for name in ("R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    get_storage_client.cache_clear()
    yield
    get_storage_client.cache_clear()
    get_settings.cache_clear()


def _make_pdf(pages: list[str]) -> bytes:
    from reportlab.pdfgen import canvas

    buf = BytesIO()
    pdf = canvas.Canvas(buf)
    for line in pages:
        pdf.drawString(72, 720, line)
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


def _make_docx(paragraphs: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    for para in paragraphs:
        doc.add_paragraph(para)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- unit


@pytest.mark.unit
def test_resolve_content_type_allowlist() -> None:
    assert resolve_content_type("a.PDF", "application/pdf") == PDF
    assert resolve_content_type("notes.md", "text/plain") == "text/markdown"
    assert resolve_content_type("a.docx", "application/octet-stream") == DOCX
    assert resolve_content_type("a.exe", "application/octet-stream") is None
    assert resolve_content_type("a.pdf", "text/html") is None  # declared type contradicts
    assert resolve_content_type("noextension", None) is None


@pytest.mark.unit
def test_chunk_offsets_locate_text_within_page() -> None:
    page = Page(3, NOTE)
    chunks = chunk_pages([page])
    assert len(chunks) == 2
    for chunk in chunks:
        assert page.text[chunk.start : chunk.end].strip() == chunk.text
        assert chunk.page == 3
    assert chunks[0].span_label == "p.3 ¶1"
    assert chunks[1].span_label == "p.3 ¶2"


@pytest.mark.unit
def test_pdf_extraction_keeps_page_numbers() -> None:
    pages = extract_pages(_make_pdf([PARA_1[:80], PARA_2[:80]]), PDF)
    assert [p.number for p in pages] == [1, 2]
    assert "Acme" in pages[0].text and "Channel" in pages[1].text


@pytest.mark.unit
def test_docx_extraction_reads_paragraphs() -> None:
    pages = extract_pages(_make_docx([PARA_1, PARA_2]), DOCX)
    assert len(pages) == 1 and pages[0].number is None
    assert chunk_pages(pages)[0].span_label == "¶1"


@pytest.mark.unit
def test_non_redistributable_evidence_shows_citation_not_span_text() -> None:
    when = datetime(2026, 3, 4, tzinfo=UTC)
    secret = "SECRET broker span text"
    row = Evidence(
        source_type="customer_upload",
        source_ref="broker-note.pdf",
        span="p.2 ¶1",
        content=secret,
        license="customer_upload",
        redistributable=False,
        page=2,
        published_at=when,
        retrieved_at=when,
    )
    public = Evidence(
        source_type="news",
        source_ref="https://example.com/a",
        span="para 1",
        content="public text",
        license="public",
        redistributable=True,
    )
    rendered = _evidence_list([row, public])
    assert "broker-note.pdf" in rendered and "p.2" in rendered and "2026-03-04" in rendered
    assert secret not in rendered
    assert "https://example.com/a" in rendered


# ------------------------------------------------------------------- integration


@pytest_asyncio.fixture
async def rls_probe_role(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Non-superuser role: the bootstrap superuser bypasses RLS even when it is FORCEd."""
    async with session_factory() as session:
        await session.execute(
            text(
                """
                DO $$ BEGIN
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'quorum_rls_probe') THEN
                        CREATE ROLE quorum_rls_probe NOLOGIN NOSUPERUSER NOBYPASSRLS;
                    END IF;
                END $$
                """
            )
        )
        await session.execute(
            text("GRANT SELECT ON research_documents, evidence, ingestion_runs TO quorum_rls_probe")
        )
        await session.commit()


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    """Capture queued document jobs instead of needing Redis; tests run the task inline."""
    calls: list[UUID] = []

    async def _fake(_settings, *, document_id: UUID, org_id: UUID) -> None:
        calls.append(document_id)

    monkeypatch.setattr("quorum.api.v1.documents.enqueue_document_job", _fake)
    return calls


async def _upload(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    name: str = "note.txt",
    data: bytes = NOTE.encode(),
    content_type: str = "text/plain",
    tickers: str = "ACME",
    document_date: str | None = None,
):
    form = {"tickers": tickers}
    if document_date:
        form["document_date"] = document_date
    return await client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, data, content_type)},
        data=form,
    )


async def _process(factory: async_sessionmaker[AsyncSession], org_id: UUID, doc_id: str) -> int:
    async with factory() as session:
        return await DocumentService().process_document(session, org_id, UUID(doc_id))


def _headers(org: Organization, role: str = Role.ANALYST) -> dict[str, str]:
    return dev_auth_header(org.id, role, f"docs-{uuid4().hex[:8]}@test.quorum")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_upload_extracts_to_cited_evidence_with_spans(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    response = await _upload(async_client, headers)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending" and body["duplicate"] is False
    assert enqueued == [UUID(body["id"])]

    assert await _process(session_factory, org_a.id, body["id"]) == 2

    fetched = await async_client.get(f"/api/v1/documents/{body['id']}", headers=headers)
    assert fetched.json()["status"] == "ready" and fetched.json()["chunk_count"] == 2

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(Evidence)
                    .where(Evidence.document_id == UUID(body["id"]))
                    .order_by(Evidence.char_start)
                )
            )
            .scalars()
            .all()
        )
    assert [r.span for r in rows] == ["¶1", "¶2"]
    first = rows[0]
    assert first.source_type == "customer_upload" and first.source_ref == "note.txt"
    assert first.license == "customer_upload" and first.redistributable is False
    assert first.embedding is not None and len(first.embedding) == 1536
    assert NOTE[first.char_start : first.char_end].strip() == first.content
    assert first.published_at is not None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_pdf_upload_records_page_numbers(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    pdf = _make_pdf([PARA_1[:90], PARA_2[:90]])
    body = (await _upload(async_client, headers, name="r.pdf", data=pdf, content_type=PDF)).json()
    assert await _process(session_factory, org_a.id, body["id"]) == 2
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(Evidence)
                    .where(Evidence.document_id == UUID(body["id"]))
                    .order_by(Evidence.page)
                )
            )
            .scalars()
            .all()
        )
    assert [(r.page, r.span) for r in rows] == [(1, "p.1 ¶1"), (2, "p.2 ¶1")]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_corrupt_upload_marks_document_failed(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    body = (
        await _upload(async_client, headers, name="bad.pdf", data=b"not a pdf", content_type=PDF)
    ).json()
    assert await _process(session_factory, org_a.id, body["id"]) == 0
    fetched = (await async_client.get(f"/api/v1/documents/{body['id']}", headers=headers)).json()
    assert fetched["status"] == "failed" and fetched["error_message"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_rejects_bad_type_empty_oversize_and_viewer(
    async_client: AsyncClient,
    org_a: Organization,
    monkeypatch: pytest.MonkeyPatch,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    bad_type = await _upload(
        async_client, headers, name="x.exe", data=b"MZ", content_type="application/x-msdownload"
    )
    assert bad_type.status_code == 415
    assert (await _upload(async_client, headers, data=b"")).status_code == 422
    assert (await _upload(async_client, headers, tickers="bad ticker!")).status_code == 422

    monkeypatch.setenv("DOCUMENT_MAX_BYTES", "100")
    get_settings.cache_clear()
    too_big = await _upload(async_client, headers, data=b"a" * 101)
    assert too_big.status_code == 413

    viewer = await _upload(async_client, _headers(org_a, Role.VIEWER))
    assert viewer.status_code == 403
    assert enqueued == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_same_content_is_deduped_per_org(
    async_client: AsyncClient,
    org_a: Organization,
    org_b: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    first = await _upload(async_client, headers)
    second = await _upload(async_client, headers, name="renamed.txt")
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"] and second.json()["duplicate"] is True
    assert len(enqueued) == 1
    # Another org uploading the same bytes gets its own document.
    other = await _upload(async_client, _headers(org_b))
    assert other.status_code == 202 and other.json()["id"] != first.json()["id"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_documents_and_evidence_are_isolated_between_orgs(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    enqueued: list[UUID],
    rls_probe_role: None,
) -> None:
    body = (await _upload(async_client, _headers(org_a))).json()
    await _process(session_factory, org_a.id, body["id"])
    headers_b = _headers(org_b)

    assert (await async_client.get("/api/v1/documents", headers=headers_b)).json() == []
    assert (
        await async_client.get(f"/api/v1/documents/{body['id']}", headers=headers_b)
    ).status_code == 404
    assert (
        await async_client.delete(f"/api/v1/documents/{body['id']}", headers=headers_b)
    ).status_code == 404

    async with session_factory() as session:
        await set_org_context(session, org_b.id)
        await session.execute(text("SET LOCAL ROLE quorum_rls_probe"))
        assert (await session.execute(select(ResearchDocument))).scalars().all() == []
        assert (
            await session.execute(select(Evidence).where(Evidence.document_id == UUID(body["id"])))
        ).scalars().all() == []
        assert await EvidenceRepository().list_for_ticker(session, org_b.id, "ACME") == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_run_evidence_loading_includes_uploads_and_honours_as_of(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    body = (await _upload(async_client, headers, document_date="2026-01-15T00:00:00+00:00")).json()
    await _process(session_factory, org_a.id, body["id"])
    repo = EvidenceRepository()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        live = await repo.list_for_ticker(session, org_a.id, "acme")
        assert len(live) == 2 and {r.source_type for r in live} == {"customer_upload"}
        before = datetime(2026, 1, 14, tzinfo=UTC)
        after = datetime(2026, 1, 16, tzinfo=UTC)
        assert await repo.list_for_ticker(session, org_a.id, "ACME", as_of=before) == []
        assert len(await repo.list_for_ticker(session, org_a.id, "ACME", as_of=after)) == 2
        assert await repo.list_for_ticker(session, org_a.id, "OTHER") == []

    assert (
        await async_client.delete(f"/api/v1/documents/{body['id']}", headers=headers)
    ).status_code == 204
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        assert await repo.list_for_ticker(session, org_a.id, "ACME") == []


async def _cite_and_report(
    factory: async_sessionmaker[AsyncSession], org_id: UUID, evidence_id: UUID
) -> tuple[UUID, UUID]:
    run_id, report_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    async with factory() as session:
        await set_org_context(session, org_id)
        session.add(
            AnalysisRun(
                id=run_id,
                org_id=org_id,
                ticker_symbol="ACME",
                status="completed",
                mode="stub",
                prompt_version="v1",
                conviction=0.7,
                completed_at=now,
            )
        )
        await session.flush()
        claim = Claim(
            org_id=org_id,
            analysis_run_id=run_id,
            agent="fundamentals",
            text="Guidance was raised.",
            stance="bullish",
            confidence=0.8,
        )
        session.add(claim)
        await session.flush()
        session.add(ClaimEvidence(claim_id=claim.id, evidence_id=evidence_id))
        session.add(
            Report(
                id=report_id,
                org_id=org_id,
                analysis_run_id=run_id,
                storage_url=f"stub://local/{org_id}/{run_id}/report.html",
                format="html",
                expires_at=now + timedelta(days=7),
                watermark="Not investment advice",
                created_at=now,
            )
        )
        await session.commit()
    return run_id, report_id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_shared_report_redacts_span_text_but_keeps_citation(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    body = (await _upload(async_client, headers, name="broker.txt")).json()
    await _process(session_factory, org_a.id, body["id"])
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = (
            (
                await session.execute(
                    select(Evidence).where(Evidence.document_id == UUID(body["id"]))
                )
            )
            .scalars()
            .first()
        )
        assert row is not None
        evidence_id = row.id
    _, report_id = await _cite_and_report(session_factory, org_a.id, evidence_id)

    async with session_factory() as session:
        content = await ReportService().get_report_content(session, org_a.id, report_id)
    assert content is not None
    html_body = content[1].decode()
    assert "broker.txt" in html_body and "licensed text withheld" in html_body
    assert PARA_1[:40] not in html_body and PARA_2[:40] not in html_body

    # The authenticated org still reads the span through the evidence API.
    internal = await async_client.post(
        "/api/v1/ingestion/evidence/batch", headers=headers, json={"ids": [str(evidence_id)]}
    )
    assert internal.status_code == 200
    item = internal.json()[0]
    assert item["redistributable"] is False and item["content"] in NOTE


@pytest.mark.integration
@pytest.mark.asyncio
async def test_delete_keeps_cited_evidence_and_audits(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    enqueued: list[UUID],
) -> None:
    headers = _headers(org_a)
    body = (await _upload(async_client, headers)).json()
    await _process(session_factory, org_a.id, body["id"])
    doc_id = UUID(body["id"])
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(Evidence)
                    .where(Evidence.document_id == doc_id)
                    .order_by(Evidence.char_start)
                )
            )
            .scalars()
            .all()
        )
        cited_id, uncited_id = rows[0].id, rows[1].id
    await _cite_and_report(session_factory, org_a.id, cited_id)

    assert (
        await async_client.delete(f"/api/v1/documents/{body['id']}", headers=headers)
    ).status_code == 204
    assert (await async_client.get("/api/v1/documents", headers=headers)).json() == []
    assert (
        await async_client.get(f"/api/v1/documents/{body['id']}", headers=headers)
    ).status_code == 404

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        remaining = {
            r.id
            for r in (
                await session.execute(select(Evidence).where(Evidence.document_id == doc_id))
            ).scalars()
        }
        assert remaining == {cited_id} and uncited_id not in remaining
        doc = (
            await session.execute(select(ResearchDocument).where(ResearchDocument.id == doc_id))
        ).scalar_one()
        assert doc.deleted_at is not None and doc.status == "deleted"
        actions = {
            a.action
            for a in (
                await session.execute(select(AuditLog).where(AuditLog.resource_id == doc_id))
            ).scalars()
        }
        assert actions == {"document_uploaded", "document_deleted"}
        # A deleted file can be uploaded again (dedupe only covers live documents).
    again = await _upload(async_client, headers)
    assert again.status_code == 202
