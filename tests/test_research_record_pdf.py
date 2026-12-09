"""PDF rendering of the per-run research record."""

from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from quorum.domain.enums import AuditAction, Role
from quorum.domain.models import AuditLog, Organization, User
from quorum.domain.research_record import build_envelope, mode_warning
from quorum.infra.db import set_org_context
from quorum.services.research_record_pdf import (
    EVIDENCE_EXCERPT_CHARS,
    render_research_record_html,
    render_research_record_pdf,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header
from tests.test_research_record import _record_path, _seed_completed_run


def _envelope(*, mode: str = "live", claim_text: str = "Margins expand.", content: str = "x"):
    ev_id = str(uuid4())
    record = {
        "run": {
            "id": str(uuid4()),
            "ticker": "AAPL",
            "mode": mode,
            "mode_warning": mode_warning(mode),
            "prompt_version": "v1",
            "cost_usd": 0.1234,
            "llm_routes": {"portfolio_manager": "anthropic/claude-sonnet-5"},
        },
        "claims": [
            {
                "id": str(uuid4()),
                "agent": "fundamentals_analyst",
                "stance": "bullish",
                "confidence": 0.7,
                "text": claim_text,
                "evidence_ids": [ev_id],
            }
        ],
        "evidence": [
            {"id": ev_id, "source_type": "sec_filing", "source_ref": "10-K", "content": content}
        ],
        "debate": [{"debate_type": "investment", "round": 1, "speaker": "bear", "content": "No."}],
        "decision": {"action": "buy", "conviction": 0.6, "dissent_summary": "Bear: China."},
        "human_review": [],
        "disclaimer": "This is research tooling, not investment advice.",
    }
    return build_envelope(record, exported_at=datetime.now(UTC), exported_by=None)


def _pdf_text(pdf: bytes) -> str:
    text = " ".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
    return " ".join(text.split())  # table cells wrap lines; compare on collapsed whitespace


@pytest.mark.unit
def test_html_escapes_model_text_and_labels_evidence() -> None:
    html = render_research_record_html(_envelope(claim_text="<script>alert(1)</script>"))
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert ">E1</strong>" in html  # evidence label, cited from the claims table
    assert "anthropic/claude-sonnet-5" in html


@pytest.mark.unit
def test_html_labels_stub_runs_and_cuts_long_evidence() -> None:
    html = render_research_record_html(
        _envelope(mode="stub", content="y" * (EVIDENCE_EXCERPT_CHARS + 50))
    )
    assert "STUB MODE" in html
    assert "full text in JSON record" in html
    assert "y" * (EVIDENCE_EXCERPT_CHARS + 1) not in html


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pdf_prints_hash_and_disclaimer_on_every_page() -> None:
    # A long debate so the record spills onto several pages.
    envelope = _envelope(content="Services revenue grew. " * 50)
    envelope["record"]["debate"] = [
        {"debate_type": "investment", "round": r, "speaker": "bull", "content": "Long. " * 200}
        for r in range(1, 6)
    ]
    pdf = await render_research_record_pdf(envelope)
    assert pdf.startswith(b"%PDF")
    pages = PdfReader(BytesIO(pdf)).pages
    assert len(pages) > 1
    for page in pages:
        text = " ".join((page.extract_text() or "").split())
        assert "Not investment advice" in text
        assert envelope["content_sha256"] in text.replace(" ", "")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_pdf_export_matches_json_hash_and_is_audited(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a,
) -> None:
    run_id = await _seed_completed_run(session_factory, org_a, user_a)
    headers = dev_auth_header(
        org_a.id, Role.ANALYST, f"analyst-{uuid4().hex[:8]}@test.quorum", user_id=user_a_clerk_sub
    )
    pdf_path = f"{_record_path(run_id)}.pdf"

    json_sha = (await async_client.get(_record_path(run_id), headers=headers)).json()[
        "content_sha256"
    ]
    resp = await async_client.get(pdf_path, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["x-content-sha256"] == json_sha
    assert f"research-record-{run_id}.pdf" in resp.headers["content-disposition"]
    text = _pdf_text(resp.content)
    assert "Services growth offsets hardware softness." in text
    assert "China demand is a real risk." in text

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.resource_id == run_id,
                        AuditLog.action == AuditAction.RESEARCH_RECORD_EXPORTED,
                    )
                )
            )
            .scalars()
            .all()
        )
    assert sorted(r.metadata_["format"] for r in rows) == ["json", "pdf"]
    assert all(r.metadata_["content_sha256"] == json_sha for r in rows)

    viewer = dev_auth_header(org_a.id, Role.VIEWER, f"viewer-{uuid4().hex[:8]}@test.quorum")
    assert (await async_client.get(pdf_path, headers=viewer)).status_code == 403
