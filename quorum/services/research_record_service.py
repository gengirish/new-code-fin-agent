"""Build the per-run research record a CCO or IC can be handed for one analysis run."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import ConflictError, NotFoundError
from quorum.domain.models import AnalysisRun, AuditLog, Claim, DebateTranscript, Decision, Evidence
from quorum.domain.research_record import (
    RECORD_DISCLAIMER,
    build_envelope,
    mode_warning,
)
from quorum.infra.db import set_org_context
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.audit_log import AuditLogRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.evidence import EvidenceRepository
from quorum.services.audit_service import AuditService
from quorum.services.research_record_pdf import render_research_record_pdf

# Run statuses whose content is final and can be exported as a record.
_EXPORTABLE_STATUSES = frozenset({"completed"})


class ResearchRecordService:
    def __init__(
        self,
        *,
        audit_service: AuditService | None = None,
        run_repo: AnalysisRunRepository | None = None,
        claim_repo: ClaimRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        debate_repo: DebateRepository | None = None,
        decision_repo: DecisionRepository | None = None,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._audit_service = audit_service or AuditService()
        self._run_repo = run_repo or AnalysisRunRepository()
        self._claim_repo = claim_repo or ClaimRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._debate_repo = debate_repo or DebateRepository()
        self._decision_repo = decision_repo or DecisionRepository()
        self._audit_repo = audit_repo or AuditLogRepository()

    async def export_run_record(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        actor_user_id: UUID | None,
    ) -> dict[str, Any]:
        """Return the hashed record envelope and append a ``research_record_exported`` audit row."""
        envelope = await self._build_envelope(session, org_id, run_id, actor_user_id)
        await self._record_export(session, org_id, run_id, actor_user_id, envelope, "json")
        return envelope

    async def export_run_record_pdf(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        actor_user_id: UUID | None,
    ) -> tuple[bytes, str]:
        """Render the same record as a PDF. Returns ``(pdf_bytes, content_sha256)``.

        The PDF prints the record's hash, which matches the JSON export of the same run.
        """
        envelope = await self._build_envelope(session, org_id, run_id, actor_user_id)
        pdf = await render_research_record_pdf(envelope)
        await self._record_export(session, org_id, run_id, actor_user_id, envelope, "pdf")
        return pdf, str(envelope["content_sha256"])

    async def _record_export(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        actor_user_id: UUID | None,
        envelope: dict[str, Any],
        fmt: str,
    ) -> None:
        await self._audit_service.record(
            session,
            org_id,
            AuditAction.RESEARCH_RECORD_EXPORTED,
            AuditResourceType.ANALYSIS_RUN,
            actor_user_id=actor_user_id,
            resource_id=run_id,
            metadata={"content_sha256": envelope["content_sha256"], "format": fmt},
        )

    async def _build_envelope(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        actor_user_id: UUID | None,
    ) -> dict[str, Any]:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            raise NotFoundError(f"Analysis run {run_id} not found")
        if run.status not in _EXPORTABLE_STATUSES:
            raise ConflictError(
                f"Run {run_id} is {run.status}; only completed runs can be exported as a record"
            )

        claims = await self._claim_repo.list_by_run(session, run_id, org_id=org_id)
        links = await self._claim_repo.evidence_ids_by_claim(
            session, [c.id for c in claims], org_id=org_id
        )
        cited_ids = sorted({eid for ids in links.values() for eid in ids}, key=str)
        evidence = await self._evidence_repo.get_by_ids(session, org_id, cited_ids)
        debates = await self._debate_repo.list_by_run(session, run_id, org_id=org_id)
        decision = await self._decision_repo.get_by_run_id(session, run_id, org_id=org_id)
        reviews = await self._audit_repo.list_for_resource(
            session, run_id, action=str(AuditAction.HITL_REVIEW_SUBMITTED), org_id=org_id
        )

        record = {
            "run": _run_section(run),
            "claims": _claims_section(claims, links),
            "evidence": _evidence_section(evidence),
            "debate": _debate_section(debates),
            "decision": _decision_section(decision),
            "human_review": [_review_entry(r) for r in reviews],
            "disclaimer": RECORD_DISCLAIMER,
        }
        return build_envelope(record, exported_at=datetime.now(UTC), exported_by=actor_user_id)


def _run_section(run: AnalysisRun) -> dict[str, Any]:
    config = dict(run.config or {})
    routes = config.get("llm_routes")
    return {
        "id": run.id,
        "ticker": run.ticker_symbol,
        "mode": run.mode,
        "mode_warning": mode_warning(run.mode),
        "data_quality": dict(run.data_quality or {}),
        "prompt_version": run.prompt_version,
        # Recorded per node from this release on; older runs did not store them.
        "llm_routes": dict(routes) if isinstance(routes, dict) and routes else None,
        "cost_usd": float(run.cost_usd) if run.cost_usd is not None else None,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "trust": config.get("trust") or {},
    }


def _claims_section(claims: list[Claim], links: dict[UUID, list[UUID]]) -> list[dict[str, Any]]:
    rows = [
        {
            "id": c.id,
            "agent": c.agent,
            "stance": c.stance,
            "confidence": c.confidence,
            "text": c.text,
            "evidence_ids": sorted((str(e) for e in links.get(c.id, [])), key=str),
        }
        for c in claims
    ]
    return sorted(rows, key=lambda r: (r["agent"], r["text"], str(r["id"])))


def _evidence_section(evidence: list[Evidence]) -> list[dict[str, Any]]:
    rows = []
    for e in evidence:
        metadata = dict(e.metadata_ or {})
        url = metadata.get("url") or metadata.get("source_url")
        rows.append(
            {
                "id": e.id,
                "source_type": e.source_type,
                "source_ref": e.source_ref,
                "source_url": str(url) if url else None,
                "span": e.span,
                "content": e.content,
                "published_at": e.published_at,
                "retrieved_at": e.retrieved_at,
                "stub": bool(metadata.get("stub")),
            }
        )
    return sorted(rows, key=lambda r: str(r["id"]))


def _debate_section(debates: list[DebateTranscript]) -> list[dict[str, Any]]:
    rows = [
        {
            "debate_type": d.debate_type,
            "round": d.round,
            "speaker": d.speaker,
            "content": d.content,
        }
        for d in debates
    ]
    return sorted(rows, key=lambda r: (r["debate_type"], r["round"], r["speaker"], r["content"]))


def _decision_section(decision: Decision | None) -> dict[str, Any] | None:
    if decision is None:
        return None
    # shipped_to / shipped_at change after the run, so they stay out of the hashed record.
    return {
        "id": decision.id,
        "ticker": decision.ticker,
        "action": decision.action,
        "conviction": decision.conviction,
        "thesis_summary": decision.thesis_summary,
        "dissent_summary": decision.dissent_summary,
        "decided_at": decision.decided_at,
    }


def _review_entry(entry: AuditLog) -> dict[str, Any]:
    metadata = dict(entry.metadata_ or {})
    return {
        "reviewed_at": entry.created_at,
        "reviewer_user_id": entry.actor_user_id,
        "auto_approved": bool(metadata.get("auto_approved")),
        # "autopilot_auto_approved" when the D9 sweep approved it; absent before that.
        "approval": metadata.get("approval"),
        "hours_waited": metadata.get("hours_waited"),
        "action": metadata.get("action"),
        "conviction": metadata.get("conviction"),
        "thesis_override": metadata.get("thesis_override"),
        "notes": metadata.get("notes"),
    }
