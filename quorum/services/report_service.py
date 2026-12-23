"""Generate cited HTML/PDF investment thesis reports and upload to R2."""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.approval import approval_label
from quorum.domain.data_quality import stubbed_sources, unavailable_sources
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.models import AnalysisRun, Claim, Evidence, Report
from quorum.infra.db import set_org_context
from quorum.infra.storage import DISCLAIMER_WATERMARK, StorageClient, get_storage_client
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.repositories.evidence import EvidenceRepository
from quorum.repositories.report import ReportRepository
from quorum.services.audit_service import AuditService
from quorum.services.report_pdf import html_to_pdf

REPORT_TTL_DAYS = 7
SIGNED_URL_TTL_SECONDS = 3600
REPORTABLE_STATUSES = frozenset({"completed", "awaiting_review"})
ReportFormat = Literal["html", "pdf"]


@dataclass
class ClaimWithEvidence:
    claim: Claim
    evidence: list[Evidence]


class ReportService:
    def __init__(
        self,
        report_repo: ReportRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
        claim_repo: ClaimRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        debate_repo: DebateRepository | None = None,
        storage: StorageClient | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._report_repo = report_repo or ReportRepository()
        self._run_repo = run_repo or AnalysisRunRepository()
        self._claim_repo = claim_repo or ClaimRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._debate_repo = debate_repo or DebateRepository()
        self._storage = storage or get_storage_client()
        self._audit_service = audit_service or AuditService()

    async def generate_report(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        format: ReportFormat = "pdf",
        actor_user_id: UUID | None = None,
    ) -> Report:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            msg = f"Analysis run {run_id} not found"
            raise ValueError(msg)
        if run.status not in REPORTABLE_STATUSES:
            msg = (
                f"Analysis run {run_id} is not reportable "
                f"(status={run.status}; need completed or awaiting_review)"
            )
            raise ValueError(msg)

        claims_with_evidence = await self._load_claims_with_evidence(session, run_id, org_id=org_id)
        debates = await self._debate_repo.list_by_run(session, run_id, org_id=org_id)
        report_html = _render_html(run, claims_with_evidence, debates)

        if format == "pdf":
            body = await html_to_pdf(report_html)
            content_type = "application/pdf"
            ext = "pdf"
        else:
            body = report_html.encode("utf-8")
            content_type = "text/html; charset=utf-8"
            ext = "html"

        key = f"{org_id}/{run_id}/report.{ext}"
        storage_url = await self._storage.upload(key, body, content_type=content_type)
        expires_at = datetime.now(UTC) + timedelta(days=REPORT_TTL_DAYS)

        report = await self._report_repo.create(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            storage_url=storage_url,
            format=format,
            expires_at=expires_at,
            watermark=DISCLAIMER_WATERMARK,
        )
        await self._audit_report_generated(
            session,
            org_id,
            report,
            ticker=run.ticker_symbol,
            actor_user_id=actor_user_id,
        )
        return report

    async def _audit_report_generated(
        self,
        session: AsyncSession,
        org_id: UUID,
        report: Report,
        *,
        ticker: str,
        actor_user_id: UUID | None = None,
    ) -> None:
        await self._audit_service.record(
            session,
            org_id,
            AuditAction.REPORT_GENERATED,
            AuditResourceType.REPORT,
            actor_user_id=actor_user_id,
            resource_id=report.id,
            metadata={
                "run_id": str(report.analysis_run_id),
                "ticker": ticker,
                "format": report.format,
            },
        )

    async def get_report(
        self,
        session: AsyncSession,
        org_id: UUID,
        report_id: UUID,
    ) -> tuple[Report, str] | None:
        """Return report row and a download URL (presigned or API path when storage is stub)."""
        await set_org_context(session, org_id)
        report = await self._report_repo.get_by_id(session, report_id, org_id=org_id)
        if report is None or report.org_id != org_id:
            return None
        return report, self._download_url(report)

    async def get_report_html(
        self,
        session: AsyncSession,
        org_id: UUID,
        report_id: UUID,
    ) -> tuple[Report, str] | None:
        """Return report row and HTML content (regenerated from run data for stub storage)."""
        content = await self.get_report_content(session, org_id, report_id)
        if content is None:
            return None
        report_row, body, _media_type, _filename = content
        if report_row.format == "pdf":
            return None
        return report_row, body.decode("utf-8")

    async def get_report_content(
        self,
        session: AsyncSession,
        org_id: UUID,
        report_id: UUID,
    ) -> tuple[Report, bytes, str, str] | None:
        """Return report row, body bytes, media type, and download filename."""
        await set_org_context(session, org_id)
        report = await self._report_repo.get_by_id(session, report_id, org_id=org_id)
        if report is None or report.org_id != org_id:
            return None
        if report.expires_at < datetime.now(UTC):
            return None

        run = await self._run_repo.get_by_id(session, report.analysis_run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return None

        claims_with_evidence = await self._load_claims_with_evidence(
            session, report.analysis_run_id, org_id=org_id
        )
        debates = await self._debate_repo.list_by_run(
            session, report.analysis_run_id, org_id=org_id
        )
        report_html = _render_html(run, claims_with_evidence, debates)
        ticker = run.ticker_symbol.lower()

        if report.format == "pdf":
            body = await html_to_pdf(report_html)
            return (
                report,
                body,
                "application/pdf",
                f"quorum-report-{ticker}.pdf",
            )

        return (
            report,
            report_html.encode("utf-8"),
            "text/html; charset=utf-8",
            f"quorum-report-{ticker}.html",
        )

    async def build_email_payload(
        self,
        session: AsyncSession,
        org_id: UUID,
        report_id: UUID,
    ) -> tuple[str, str, bytes, str] | None:
        """Return subject, html body, pdf attachment bytes, and filename for email send."""
        content = await self.get_report_content(session, org_id, report_id)
        if content is None:
            return None
        report, body, media_type, filename = content
        run = await self._run_repo.get_by_id(session, report.analysis_run_id, org_id=org_id)
        if run is None:
            return None

        draft_note = ""
        if run.status == "awaiting_review":
            draft_note = (
                "<p><strong>Draft report</strong> — this thesis is awaiting human review "
                "and is not a final investment committee recommendation.</p>"
            )

        subject = f"Quorum report — {run.ticker_symbol}"
        if run.status == "awaiting_review":
            subject = f"[Draft] {subject}"

        html_body = (
            f"<p>Your Quorum investment thesis report for "
            f"<strong>{html.escape(run.ticker_symbol)}</strong> is attached.</p>"
            f"{draft_note}"
            f"<p style='color:#666;font-size:12px;'>{html.escape(DISCLAIMER_WATERMARK)}. "
            "This is research tooling, not investment advice.</p>"
        )

        if media_type == "application/pdf":
            pdf_bytes = body
        else:
            pdf_bytes = await html_to_pdf(body.decode("utf-8"))
            filename = filename.replace(".html", ".pdf")

        return subject, html_body, pdf_bytes, filename

    def _download_url(self, report: Report) -> str:
        if report.storage_url.startswith("stub://") or not self._storage.is_configured:
            return f"/api/v1/reports/{report.id}/download"
        key = StorageClient.key_from_storage_url(report.storage_url)
        if key is None:
            return report.storage_url
        return self._storage.signed_url(key, expires_in=SIGNED_URL_TTL_SECONDS)

    async def _load_claims_with_evidence(
        self,
        session: AsyncSession,
        run_id: UUID,
        *,
        org_id: UUID,
    ) -> list[ClaimWithEvidence]:
        claims = await self._claim_repo.list_by_run(session, run_id, org_id=org_id)
        if not claims:
            return []

        evidence_ids_by_claim = await self._claim_repo.evidence_ids_by_claim(
            session, [c.id for c in claims], org_id=org_id
        )
        all_evidence_ids: set[UUID] = {
            eid for eids in evidence_ids_by_claim.values() for eid in eids
        }

        evidence_by_id: dict[UUID, Evidence] = {}
        for evidence_id in all_evidence_ids:
            row = await self._evidence_repo.get_by_id(session, evidence_id, org_id=org_id)
            if row is not None:
                evidence_by_id[evidence_id] = row

        return [
            ClaimWithEvidence(
                claim=claim,
                evidence=[
                    evidence_by_id[eid]
                    for eid in evidence_ids_by_claim.get(claim.id, [])
                    if eid in evidence_by_id
                ],
            )
            for claim in claims
        ]


def _render_html(
    run: AnalysisRun,
    claims: list[ClaimWithEvidence],
    debates: list,
) -> str:
    bull_claims = [c for c in claims if c.claim.stance == "bullish"]
    bear_claims = [c for c in claims if c.claim.stance == "bearish"]
    risk_debates = [d for d in debates if d.debate_type == "risk"]
    pm_claims = [c for c in claims if c.claim.agent.lower() in {"portfolio_manager", "pm"}]

    draft_banner = ""
    if run.status == "awaiting_review":
        draft_banner = (
            '<div class="draft-banner">'
            "<strong>DRAFT</strong> — Pending human review. "
            "Not a final investment committee recommendation."
            "</div>"
        )

    quality_banner = _data_quality_banner(run)
    approval_banner = _approval_banner(run)

    sections = [
        _section("Executive Summary", _executive_summary(run, pm_claims)),
        _section("Bull Case", _claims_block(bull_claims)),
        _section("Bear Case", _claims_block(bear_claims)),
        _section("Risk Committee Dissent", _debate_block(risk_debates)),
        _section("Final Recommendation", _claims_block(pm_claims or claims[:3])),
        _section(
            "Methodology",
            f"<p>Ticker: {html.escape(run.ticker_symbol)}</p>"
            f"<p>Run ID: {html.escape(str(run.id))}</p>"
            f"<p>Prompt version: {html.escape(run.prompt_version)}</p>"
            f"<p>Data mode: {html.escape(run.mode)}</p>"
            f"<p>Generated: "
            f"{html.escape(run.completed_at.isoformat() if run.completed_at else '')}</p>",
        ),
        _section(
            "Disclaimer",
            f'<p class="watermark"><strong>{html.escape(DISCLAIMER_WATERMARK)}</strong></p>'
            "<p>This is research tooling, not investment advice. "
            "Past performance does not guarantee future results.</p>",
        ),
    ]

    body = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>Quorum Report — {html.escape(run.ticker_symbol)}</title>
  <style>
    body {{ font-family: Georgia, serif; max-width: 800px; margin: 2rem auto; line-height: 1.5; }}
    h1, h2 {{ color: #1a1a2e; }}
    .claim {{ margin-bottom: 1rem; padding-left: 1rem; border-left: 3px solid #ccc; }}
    .evidence {{ font-size: 0.85rem; color: #444; margin-left: 1rem; }}
    .watermark {{ color: #888; font-size: 0.9rem; }}
    .quality-banner {{
      background: #f8d7da; border: 1px solid #f1aeb5; color: #58151c;
      padding: 0.75rem 1rem; margin-bottom: 1.5rem; border-radius: 4px;
    }}
    .draft-banner {{
      background: #fff3cd; border: 1px solid #f0c36d; color: #664d03;
      padding: 0.75rem 1rem; margin-bottom: 1.5rem; border-radius: 4px;
    }}
    footer {{ margin-top: 2rem; font-size: 0.75rem; color: #666; }}
  </style>
</head>
<body>
  {quality_banner}
  {approval_banner}
  {draft_banner}
  <h1>Investment Thesis — {html.escape(run.ticker_symbol)}</h1>
  {body}
  <footer>Run {html.escape(str(run.id))} · Prompt {html.escape(run.prompt_version)}</footer>
</body>
</html>"""


def _approval_banner(run: AnalysisRun) -> str:
    """Say so when no human approved the decision (QA D9); empty for human approvals."""
    label = approval_label((run.config or {}).get("approval"))
    if label is None:
        return ""
    return f'<div class="draft-banner"><strong>AUTO-APPROVED</strong> — {html.escape(label)}.</div>'


def _data_quality_banner(run: AnalysisRun) -> str:
    """Label reports built on stub output or stub evidence; empty for live runs."""
    if run.mode == "stub":
        return (
            '<div class="quality-banner"><strong>STUB RUN</strong> — Deterministic '
            "placeholder output, not live analysis. Do not share with clients or IC.</div>"
        )
    if run.mode == "degraded":
        stubbed = stubbed_sources(run.data_quality)
        unreachable = unavailable_sources(run.data_quality)
        parts = []
        if unreachable:
            parts.append(
                "These sources were unreachable, so the analysis ran without them: "
                f"{html.escape(', '.join(unreachable))}."
            )
        if stubbed or not unreachable:
            sources = ", ".join(stubbed) or "one or more sources"
            parts.append(
                f"Synthetic evidence was substituted for: {html.escape(sources)}. "
                "Claims citing it are not backed by real data."
            )
        return (
            f'<div class="quality-banner"><strong>DEGRADED DATA</strong> — {" ".join(parts)}</div>'
        )
    return ""


def _section(title: str, content: str) -> str:
    return f"<section><h2>{html.escape(title)}</h2>{content}</section>"


def _executive_summary(run: AnalysisRun, pm_claims: list[ClaimWithEvidence]) -> str:
    conviction = f"{run.conviction:.0%}" if run.conviction is not None else "N/A"
    summary = pm_claims[0].claim.text if pm_claims else "See detailed claims below."
    return (
        f"<p><strong>Conviction:</strong> {html.escape(conviction)}</p>"
        f"<p>{html.escape(summary)}</p>"
    )


def _claims_block(claims: list[ClaimWithEvidence]) -> str:
    if not claims:
        return "<p><em>No claims recorded.</em></p>"
    parts: list[str] = []
    for item in claims:
        parts.append(
            f'<div class="claim">'
            f"<p><strong>{html.escape(item.claim.agent)}</strong> "
            f"({html.escape(item.claim.stance)}, "
            f"{item.claim.confidence:.0%}): "
            f"{html.escape(item.claim.text)}</p>"
            f"{_evidence_list(item.evidence)}"
            f"</div>"
        )
    return "\n".join(parts)


def _citation_date(row: Evidence) -> str:
    when = row.published_at or row.retrieved_at
    return when.date().isoformat() if when else ""


def _evidence_list(evidence_rows: list[Evidence]) -> str:
    """Citation lines for a claim. Reports are shareable artifacts, so a row that is not
    redistributable (customer uploads, licensed vendor data) is cited by source, page and
    date only; its span text never appears here."""
    if not evidence_rows:
        return ""
    items = []
    for row in evidence_rows:
        if row.redistributable:
            span = f" [{html.escape(row.span)}]" if row.span else ""
            line = f"{html.escape(row.source_type)}: {html.escape(row.source_ref)}{span}"
        else:
            page = f", p.{row.page}" if row.page is not None else ""
            when = _citation_date(row)
            date = f", {html.escape(when)}" if when else ""
            line = (
                f"{html.escape(row.license)}: {html.escape(row.source_ref)}{page}{date} "
                f"<em>(licensed text withheld)</em>"
            )
        items.append(f'<div class="evidence">↳ {line}</div>')
    return "\n".join(items)


def _debate_block(debates: list) -> str:
    if not debates:
        return "<p><em>No risk debate transcripts.</em></p>"
    parts = []
    for row in debates:
        parts.append(
            f"<p><strong>{html.escape(row.speaker)}</strong> "
            f"(round {row.round}): {html.escape(row.content)}</p>"
        )
    return "\n".join(parts)
