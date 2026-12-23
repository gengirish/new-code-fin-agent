"""Use-cases behind the MCP tools.

Each method authorizes the caller's API-key scope, audits the call, and returns a
JSON-safe dict that carries the disclaimer and run mode. Nothing here approves,
resumes, or edits a PM decision: human-in-the-loop review stays in the Quorum UI so
the audit trail always names the human who approved.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.config import Settings, get_settings
from quorum.domain.auth import OrgContext
from quorum.domain.data_quality import derive_run_mode
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import (
    NotFoundError,
    PermissionDeniedError,
    ServiceUnavailableError,
    ValidationFailedError,
)
from quorum.domain.mcp_payloads import (
    debate_summaries,
    decision_payload,
    envelope,
    evidence_payload,
    lesson_payload,
    outcome_payload,
    trust_fields,
)
from quorum.domain.scopes import (
    EVIDENCE_READ,
    JOURNAL_READ,
    RUNS_READ,
    RUNS_WRITE,
)
from quorum.infra.db import set_org_context
from quorum.infra.queue import enqueue_analysis_job
from quorum.ingestion.base import ingestion_stub_enabled
from quorum.repositories.debate import DebateRepository
from quorum.repositories.decision import DecisionRepository
from quorum.services.analysis_helpers import trust_from_run_config
from quorum.services.analysis_service import AnalysisService
from quorum.services.audit_service import AuditService
from quorum.services.evidence_service import EvidenceService
from quorum.services.memory_service import MemoryService

logger = logging.getLogger(__name__)

_TICKER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-^=]{0,31}$")
_SEARCH_LIMIT = 20


def _parse_day(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError as exc:
        raise ValidationFailedError(f"{field} must be an ISO date (YYYY-MM-DD)") from exc


def _environment_mode() -> str:
    return derive_run_mode(llm_stub=stub_mode_enabled(), ingestion_stub=ingestion_stub_enabled())


class McpToolService:
    def __init__(
        self,
        *,
        analysis_service: AnalysisService | None = None,
        memory_service: MemoryService | None = None,
        evidence_service: EvidenceService | None = None,
        decision_repo: DecisionRepository | None = None,
        debate_repo: DebateRepository | None = None,
        audit_service: AuditService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._analysis = analysis_service or AnalysisService(settings=self._settings)
        self._memory = memory_service or MemoryService()
        self._evidence = evidence_service or EvidenceService()
        self._decision_repo = decision_repo or DecisionRepository()
        self._debate_repo = debate_repo or DebateRepository()
        self._audit = audit_service or AuditService()

    async def _begin(
        self,
        session: AsyncSession,
        org: OrgContext,
        tool: str,
        scope: str,
        *,
        ticker: str | None = None,
        resource_id: UUID | None = None,
    ) -> None:
        """Audit the call (allowed or not), then enforce the tool's scope."""
        allowed = org.scopes is None or scope in org.scopes
        await set_org_context(session, org.org_id)
        await self._audit.record(
            session,
            org.org_id,
            AuditAction.MCP_TOOL_CALLED,
            AuditResourceType.API_KEY,
            actor_user_id=org.user_id,
            resource_id=org.api_key_id,
            metadata={
                "tool": tool,
                "ticker": ticker,
                "scope": scope,
                "allowed": allowed,
                "key_id": str(org.api_key_id) if org.api_key_id else None,
                "target_id": str(resource_id) if resource_id else None,
            },
        )
        if not allowed:
            raise PermissionDeniedError(f"API key is missing required scope: {scope}")

    async def start_analysis(
        self,
        session: AsyncSession,
        org: OrgContext,
        ticker: str,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        """Create a run and hand it to the Arq worker; returns before any analysis runs."""
        await self._begin(session, org, "start_analysis", RUNS_WRITE, ticker=ticker)
        symbol = ticker.strip().upper()
        if not _TICKER_RE.match(symbol):
            raise ValidationFailedError("ticker is not a valid symbol")
        config: dict[str, Any] = {}
        if as_of:
            day = _parse_day(as_of, "as_of")
            if day > datetime.now(UTC).date():
                raise ValidationFailedError("as_of cannot be in the future")
            config["trade_date"] = day.isoformat()

        run_id, status = await self._analysis.create_run(
            session,
            org.org_id,
            symbol,
            config,
            actor_user_id=org.user_id,
            source="mcp",
        )
        run = await self._analysis.get_run(session, org.org_id, run_id)
        # The worker reads the run row, so it must be committed before the job is queued.
        await session.commit()
        try:
            await enqueue_analysis_job(
                self._settings, run_id=run_id, org_id=org.org_id, ticker=symbol
            )
        except Exception as exc:
            logger.exception("MCP start_analysis could not enqueue run %s", run_id)
            await self._analysis.fail_run_if_active(
                session, org.org_id, run_id, "Analysis queue unavailable"
            )
            raise ServiceUnavailableError("Analysis queue unavailable") from exc

        return envelope(
            run.mode if run else _environment_mode(),
            run_id=str(run_id),
            ticker=symbol,
            status=status,
            as_of=config.get("trade_date"),
            note="Queued. Poll get_run_status; fetch get_thesis once it completes.",
        )

    async def get_run_status(
        self, session: AsyncSession, org: OrgContext, run_id: UUID
    ) -> dict[str, Any]:
        await self._begin(session, org, "get_run_status", RUNS_READ, resource_id=run_id)
        run = await self._require_run(session, org, run_id)
        events = await self._analysis.get_run_timeline(session, org.org_id, run_id) or []
        stages = [e for e in events if e.get("type") == "agent_step"]
        current = stages[-1] if stages else None
        return envelope(
            run.mode,
            run_id=str(run.id),
            ticker=run.ticker_symbol,
            status=run.status,
            stages_completed=len([s for s in stages if s.get("status") == "completed"]),
            current_stage=current.get("agent") if current else None,
            conviction=run.conviction,
            error=run.error_message,
            started_at=run.started_at.isoformat(),
            completed_at=run.completed_at.isoformat() if run.completed_at else None,
            awaiting_human_review=run.status == "awaiting_review",
        )

    async def get_thesis(
        self, session: AsyncSession, org: OrgContext, run_id: UUID
    ) -> dict[str, Any]:
        await self._begin(session, org, "get_thesis", RUNS_READ, resource_id=run_id)
        run = await self._require_run(session, org, run_id)
        decision = await self._decision_repo.get_by_run_id(session, run_id, org_id=org.org_id)
        debates = await self._debate_repo.list_by_run(session, run_id, org_id=org.org_id)
        claims = await self._analysis.list_claims(session, org.org_id, run_id)
        links = await self._analysis.evidence_ids_by_claim(
            session, [c.id for c in claims], org_id=org.org_id
        )
        evidence_ids = sorted({e for ids in links.values() for e in ids}, key=str)
        by_id = {
            row.id: row
            for row in await self._evidence.get_by_ids(session, org.org_id, evidence_ids)
        }
        claim_payloads = [
            {
                "id": str(claim.id),
                "agent": claim.agent,
                "text": claim.text,
                "stance": claim.stance,
                "confidence": claim.confidence,
                "evidence": [
                    evidence_payload(by_id[eid], include_content=False)
                    for eid in links.get(claim.id, [])
                    if eid in by_id
                ],
            }
            for claim in claims
        ]
        return envelope(
            run.mode,
            run_id=str(run.id),
            ticker=run.ticker_symbol,
            status=run.status,
            rating=decision.action if decision else None,
            conviction=decision.conviction if decision else run.conviction,
            p_outperform=decision.p_outperform if decision else None,
            p_outperform_flags=decision.p_outperform_flags if decision else None,
            decision_id=str(decision.id) if decision else None,
            thesis_summary=decision.thesis_summary if decision else None,
            dissent=decision.dissent_summary if decision else None,
            debate=debate_summaries(debates),
            claims=claim_payloads,
            **trust_fields(trust_from_run_config(run.config)),
            note=None
            if decision
            else "No decision yet: the run is in progress or awaiting human review in the UI.",
        )

    async def search_journal(
        self,
        session: AsyncSession,
        org: OrgContext,
        ticker: str | None = None,
        since: str | None = None,
        rating: str | None = None,
    ) -> dict[str, Any]:
        await self._begin(session, org, "search_journal", JOURNAL_READ, ticker=ticker)
        since_dt = (
            datetime.combine(_parse_day(since, "since"), time.min, tzinfo=UTC) if since else None
        )
        decisions = await self._decision_repo.search_for_org(
            session,
            org.org_id,
            ticker=ticker,
            since=since_dt,
            rating=rating,
            limit=_SEARCH_LIMIT,
        )
        items = []
        for decision in decisions:
            detail = await self._memory.get_decision_detail(session, org.org_id, decision.id)
            outcomes = detail["outcomes"] if detail else []
            items.append(
                {**decision_payload(decision), "outcomes": [outcome_payload(o) for o in outcomes]}
            )
        return envelope(_environment_mode(), count=len(items), limit=_SEARCH_LIMIT, decisions=items)

    async def get_decision(
        self, session: AsyncSession, org: OrgContext, decision_id: UUID
    ) -> dict[str, Any]:
        await self._begin(session, org, "get_decision", JOURNAL_READ, resource_id=decision_id)
        detail = await self._memory.get_decision_detail(session, org.org_id, decision_id)
        if detail is None:
            raise NotFoundError("Decision not found")
        run = await self._analysis.get_run(session, org.org_id, detail["decision"].analysis_run_id)
        return envelope(
            run.mode if run else _environment_mode(),
            decision=decision_payload(detail["decision"]),
            outcomes=[outcome_payload(o) for o in detail["outcomes"]],
            lesson=lesson_payload(detail["lesson"]),
        )

    async def get_calibration(self, session: AsyncSession, org: OrgContext) -> dict[str, Any]:
        await self._begin(session, org, "get_calibration", JOURNAL_READ)
        stats = await self._memory.get_calibration_stats(session, org.org_id)
        # Rates are None when nothing is scored yet (QA D1): unscored outcomes are not
        # misses, so an empty or all-unscored journal has no hit rate rather than 0%.
        return envelope(
            _environment_mode(),
            hit_rate=_rate(stats["hit_rate"]),
            total_outcomes=int(stats["total_outcomes"]),
            scored_outcomes=int(stats["scored_outcomes"]),
            unscored_outcomes=int(stats["unscored_outcomes"]),
            correct_outcomes=int(stats["correct_outcomes"]),
            by_horizon={str(k): float(v) for k, v in stats["by_horizon"].items()},
            rolling_30d_accuracy=_rate(stats["rolling_30d_accuracy"]),
            auto_approved={
                **stats["auto_approved"],
                "hit_rate": _rate(stats["auto_approved"]["hit_rate"]),
            },
        )

    async def get_evidence(
        self, session: AsyncSession, org: OrgContext, evidence_id: UUID
    ) -> dict[str, Any]:
        await self._begin(session, org, "get_evidence", EVIDENCE_READ, resource_id=evidence_id)
        rows = await self._evidence.get_by_ids(session, org.org_id, [evidence_id])
        if not rows:
            raise NotFoundError("Evidence not found")
        row = rows[0]
        run = (
            await self._analysis.get_run(session, org.org_id, row.analysis_run_id)
            if row.analysis_run_id
            else None
        )
        return envelope(
            run.mode if run else _environment_mode(),
            evidence=evidence_payload(row),
            metadata={} if row.metadata_ is None else self._public_metadata(row.metadata_),
        )

    @staticmethod
    def _public_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in metadata.items() if k != "embedding"}

    async def _require_run(self, session: AsyncSession, org: OrgContext, run_id: UUID):
        run = await self._analysis.get_run(session, org.org_id, run_id)
        if run is None:
            raise NotFoundError("Analysis run not found")
        return run


def _rate(value: object) -> float | None:
    """A hit-rate value as float, or None when there is nothing scored to rate."""
    return None if value is None else float(value)  # type: ignore[arg-type]
