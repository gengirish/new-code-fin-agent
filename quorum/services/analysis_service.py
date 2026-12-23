"""Analysis run orchestration — create, execute LangGraph, persist claims/steps/debates."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.graph_runtime import get_or_init_compiled_graph
from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.agents.state import AgentState
from quorum.agents.stream import publish_run_event
from quorum.config import Settings, get_settings
from quorum.domain.approval import (
    AUTOPILOT_AUTO_APPROVED,
    STUB_AUTO_APPROVED,
    autopilot_approval,
    check_auto_finalize_allowed,
    hours_waited,
    stub_approval,
)
from quorum.domain.data_quality import (
    derive_run_mode,
    market_data_missing,
    no_market_data_message,
    stub_reasons_allowed,
    summarize_evidence_quality,
    summarize_source_declines,
)
from quorum.domain.enums import AuditAction, AuditResourceType
from quorum.domain.errors import ConflictError, InvalidInputError
from quorum.domain.models import AnalysisRun, Claim
from quorum.domain.timestamps import iso_utc
from quorum.domain.track_record import FINALIZATION_SOURCE
from quorum.infra.db import set_org_context
from quorum.infra.fallback_metrics import record_degraded_run
from quorum.infra.redis_client import get_redis
from quorum.infra.telemetry import log_run_cost, record_run_output, trace_analysis_run
from quorum.ingestion.base import ingestion_stub_enabled
from quorum.repositories.agent_step import AgentStepRepository
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.repositories.decision import DecisionRepository
from quorum.repositories.evidence import EvidenceRepository
from quorum.services import interrupt_cache
from quorum.services.alert_service import AlertService
from quorum.services.analysis_helpers import (
    apply_fast_demo_rounds,
    build_initial_state,
    extract_llm_routes,
    extract_run_metrics,
    extract_token_usage,
    extract_trust_payload,
    format_agent_step_transcript,
    run_evidence_as_of,
    run_lookback_as_of,
)
from quorum.services.analysis_hitl import (
    HumanResumeInput,
    InterruptStateSummary,
    build_human_feedback,
    build_human_final_decision,
    review_provenance,
    summarize_interrupt_state,
)
from quorum.services.analysis_persistence import AnalysisPersistence
from quorum.services.audit_service import AuditService
from quorum.services.billing_service import BillingService
from quorum.services.memory_service import MemoryService

logger = logging.getLogger(__name__)


class AnalysisService:
    def __init__(
        self,
        *,
        run_repo: AnalysisRunRepository | None = None,
        claim_repo: ClaimRepository | None = None,
        step_repo: AgentStepRepository | None = None,
        debate_repo: DebateRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        memory_service: MemoryService | None = None,
        billing_service: BillingService | None = None,
        audit_service: AuditService | None = None,
        alert_service: AlertService | None = None,
        redis_client: redis.Redis | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._run_repo = run_repo or AnalysisRunRepository()
        self._claim_repo = claim_repo or ClaimRepository()
        self._step_repo = step_repo or AgentStepRepository()
        self._debate_repo = debate_repo or DebateRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._memory_service = memory_service or MemoryService()
        self._decision_repo = DecisionRepository()
        self._billing_service = billing_service or BillingService()
        self._audit_service = audit_service or AuditService()
        self._alert_service = alert_service or AlertService()
        self._settings = settings or get_settings()
        self._redis = redis_client
        self._persistence = AnalysisPersistence(
            claim_repo=self._claim_repo,
            step_repo=self._step_repo,
            debate_repo=self._debate_repo,
        )

    def _get_redis(self) -> redis.Redis | None:
        if self._redis is not None:
            return self._redis
        try:
            return get_redis(self._settings)
        except Exception:
            return None

    async def create_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        ticker: str,
        config: dict | None = None,
        *,
        run_id: UUID | None = None,
        actor_user_id: UUID | None = None,
        source: str = "api",
    ) -> tuple[UUID, str]:
        await set_org_context(session, org_id)
        run_config = apply_fast_demo_rounds(dict(config or {}), self._settings)
        prompt_version = str(run_config.pop("prompt_version", "v1"))
        mode = derive_run_mode(
            llm_stub=stub_mode_enabled(), ingestion_stub=ingestion_stub_enabled()
        )
        run = await self._run_repo.create(
            session,
            org_id=org_id,
            ticker_symbol=ticker,
            config=run_config,
            prompt_version=prompt_version,
            mode=mode,
            run_id=run_id or uuid4(),
            source=source,
        )
        await self._audit_service.record(
            session,
            org_id,
            AuditAction.ANALYSIS_RUN_CREATED,
            AuditResourceType.ANALYSIS_RUN,
            actor_user_id=actor_user_id,
            resource_id=run.id,
            metadata={"ticker": ticker, "mode": mode, "source": source},
        )
        return run.id, run.status

    async def execute_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        ingestion_stats: dict[str, Any] | None = None,
    ) -> AnalysisRun:
        """Run the graph for ``run_id``.

        ``ingestion_stats`` is the stats of the ingestion that just ran for this run
        (``IngestionRun.stats``). With it, sources that declined are recorded in the
        run's data quality, and a symbol the market source has no data for fails the
        run with a "did you mean" message instead of debating an empty evidence set.
        """
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            msg = f"Analysis run {run_id} not found for org {org_id}"
            raise ValueError(msg)

        await self._run_repo.update_status(session, run_id, status="running", org_id=org_id)
        # Commit, don't flush: under NullPool a transaction held across the graph's
        # LLM calls sits idle long enough for the server to drop its connection.
        await session.commit()

        redis_client = self._get_redis()
        step_order = 0

        try:
            if market_data_missing(ingestion_stats):
                raise InvalidInputError(no_market_data_message(run.ticker_symbol, ingestion_stats))
            # A past-dated run sees only evidence published by its trade date, and a
            # live run none of the placeholder data sources wrote before D10.
            evidence_rows = await self._evidence_repo.list_for_ticker(
                session,
                org_id,
                run.ticker_symbol,
                as_of=run_evidence_as_of(run),
                stub_reasons=stub_reasons_allowed(ingestion_stub=ingestion_stub_enabled()),
            )
            mode = await self._record_data_quality(
                session, run, evidence_rows, redis_client, ingestion_stats=ingestion_stats
            )
            with trace_analysis_run(
                run_id, org_id=org_id, ticker=run.ticker_symbol, mode=mode
            ) as callbacks:
                graph = await get_or_init_compiled_graph()
                lessons_context = await self._memory_service.retrieve_relevant_lessons(
                    session,
                    org_id,
                    run.ticker_symbol,
                    # A past-dated run must not learn from outcomes that had not
                    # happened yet; None for a live run keeps today's behaviour.
                    as_of=run_lookback_as_of(run),
                )
                initial_state = build_initial_state(
                    run, evidence_rows, lessons_context=lessons_context
                )
                graph_config = {
                    "configurable": {"thread_id": str(run_id)},
                    # Empty when tracing is off. LangGraph hands these to every node,
                    # and each node's LLM call inherits them, so the whole run nests
                    # under this trace.
                    "callbacks": callbacks,
                }
                # Node 1 is an LLM call; nothing may stay open across it.
                await session.commit()

                final_values = await self._stream_graph(
                    session=session,
                    graph=graph,
                    graph_config=graph_config,
                    org_id=org_id,
                    run_id=run_id,
                    initial_state=initial_state,
                    redis_client=redis_client,
                    step_order=step_order,
                    stop_at_interrupt=True,
                )
                if final_values.get("_interrupted"):
                    await self._run_repo.merge_config(
                        session,
                        run_id,
                        {
                            "trust": extract_trust_payload(final_values),
                            "llm_routes": extract_llm_routes(final_values),
                        },
                        org_id=org_id,
                    )
                    updated = await self._run_repo.update_status(
                        session, run_id, status="awaiting_review", org_id=org_id
                    )
                    record_run_output(
                        run_id,
                        {
                            "status": "awaiting_review",
                            "confidence_band": final_values.get("confidence_band"),
                        },
                    )
                    if redis_client is not None:
                        await publish_run_event(
                            redis_client,
                            str(run_id),
                            {
                                "type": "awaiting_review",
                                "run_id": str(run_id),
                                "pending_nodes": final_values.get("_pending_nodes", []),
                                "confidence_band": final_values.get("confidence_band"),
                            },
                        )
                    assert updated is not None
                    return updated

                return await self._finalize_run(
                    session,
                    org_id=org_id,
                    run=run,
                    run_id=run_id,
                    final_values=final_values,
                    redis_client=redis_client,
                )
        except Exception as exc:
            logger.exception("execute_run failed run_id=%s", run_id)
            # The failure may be the connection itself. Roll back so the status write
            # gets a fresh transaction (org context is re-applied on begin), and never
            # let a second DB error replace the one that actually failed the run.
            try:
                await session.rollback()
                await self._run_repo.update_status(
                    session, run_id, status="failed", error_message=str(exc), org_id=org_id
                )
                await session.commit()
            except Exception:
                logger.exception("Could not mark run %s failed; the worker handler will", run_id)
            if redis_client is not None:
                await publish_run_event(
                    redis_client,
                    str(run_id),
                    {"type": "run_failed", "status": "failed", "error": str(exc)},
                )
            raise

    async def _record_data_quality(
        self,
        session: AsyncSession,
        run: AnalysisRun,
        evidence_rows: list[Any],
        redis_client: redis.Redis | None,
        *,
        ingestion_stats: dict[str, Any] | None = None,
    ) -> str:
        """Record where stub evidence entered the run and set its mode before the graph runs."""
        llm_stub = stub_mode_enabled()
        data_quality = summarize_evidence_quality(
            {"source_type": row.source_type, "metadata": row.metadata_ or {}}
            for row in evidence_rows
        )
        data_quality["llm"] = "stub" if llm_stub else "live"
        data_quality["declined_sources"] = summarize_source_declines(ingestion_stats)
        mode = derive_run_mode(
            llm_stub=llm_stub,
            ingestion_stub=ingestion_stub_enabled(),
            data_quality=data_quality,
        )
        await self._run_repo.set_data_quality(
            session, run.id, org_id=run.org_id, data_quality=data_quality, mode=mode
        )
        await session.commit()
        if mode == "degraded":
            degraded = {
                name: entry["reasons"]
                for name, entry in data_quality["sources"].items()
                if entry["stub"]
            }
            degraded.update(
                {
                    name: [entry["reason"]]
                    for name, entry in data_quality["declined_sources"].items()
                    if entry["reason"] == "unavailable"
                }
            )
            logger.warning(
                "run_degraded run_id=%s ticker=%s stub_evidence=%d sources=%s",
                run.id,
                run.ticker_symbol,
                data_quality["stub_evidence_count"],
                degraded,
            )
            await record_degraded_run(redis_client)
        return mode

    async def get_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> AnalysisRun | None:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return None
        return run

    async def fail_run_if_active(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        error_message: str,
    ) -> None:
        """Mark the run failed unless it already reached a terminal status."""
        run = await self.get_run(session, org_id, run_id)
        if run is not None and run.status not in ("completed", "failed", "cancelled"):
            await self._run_repo.update_status(
                session, run_id, status="failed", error_message=error_message, org_id=org_id
            )

    async def list_runs(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        include_failed: bool = True,
    ) -> dict[str, Any]:
        """One page of the org's runs, newest first.

        ``total`` counts the rows the page is drawn from (failed excluded when
        ``include_failed`` is false), so pagination stays consistent. ``status_counts``
        always covers every run row in the org. Failed runs are only filtered, never
        deleted (QA D5).
        """
        await set_org_context(session, org_id)
        status_counts = await self._run_repo.count_by_status(session, org_id)
        excluded = () if include_failed else ("failed",)
        total = sum(n for status, n in status_counts.items() if status not in excluded)
        runs = await self._run_repo.list_for_org(
            session, org_id, limit=limit, offset=offset, exclude_statuses=excluded
        )
        return {
            "items": runs,
            "total": total,
            "limit": limit,
            "offset": offset,
            "status_counts": status_counts,
        }

    async def prepare_run_retry(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> AnalysisRun:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            msg = f"Analysis run {run_id} not found for org {org_id}"
            raise ValueError(msg)
        if run.status not in ("pending", "failed"):
            msg = f"Run {run_id} cannot be retried from status {run.status!r}"
            raise ValueError(msg)
        reset = await self._run_repo.reset_for_retry(session, run_id, org_id=org_id)
        if reset is None:
            msg = f"Analysis run {run_id} not found for org {org_id}"
            raise ValueError(msg)
        return reset

    async def get_run_timeline(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> list[dict[str, Any]] | None:
        """Reconstruct War Room stream events from persisted agent steps and debates."""
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return None

        steps = await self._step_repo.list_by_run(session, run_id, org_id=org_id)
        debates = await self._debate_repo.list_by_run(session, run_id, org_id=org_id)
        events: list[dict[str, Any]] = []

        for step in steps:
            events.append(
                {
                    "id": str(step.id),
                    "type": "agent_step",
                    "agent": step.agent_name,
                    "step_order": step.step_order,
                    "status": step.status,
                    "completed_at": iso_utc(step.completed_at),
                    "transcript": format_agent_step_transcript(
                        step.agent_name,
                        step.output if isinstance(step.output, dict) else None,
                    ),
                }
            )

        for row in debates:
            events.append(
                {
                    "id": str(row.id),
                    "type": "debate",
                    "agent": row.speaker,
                    "round": row.round,
                    "transcript": row.content,
                }
            )

        if run.status == "completed":
            events.append(
                {
                    "type": "run_complete",
                    "status": "completed",
                    "conviction": run.conviction,
                }
            )
        elif run.status == "failed":
            events.append(
                {
                    "type": "run_failed",
                    "status": "failed",
                    "error": run.error_message,
                }
            )
        elif run.status == "awaiting_review":
            events.append(
                {
                    "type": "awaiting_review",
                    "run_id": str(run_id),
                    "status": run.status,
                }
            )

        return events

    async def list_claims(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> list[Claim]:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return []
        return await self._claim_repo.list_by_run(session, run_id, org_id=org_id)

    async def evidence_ids_by_claim(
        self,
        session: AsyncSession,
        claim_ids: list[UUID],
        *,
        org_id: UUID,
    ) -> dict[UUID, list[UUID]]:
        return await self._claim_repo.evidence_ids_by_claim(session, claim_ids, org_id=org_id)

    async def get_interrupt_state(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> InterruptStateSummary | None:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            return None

        cached = interrupt_cache.get(str(run_id), run.status)
        if cached is not None:
            return cached

        graph = await get_or_init_compiled_graph()
        graph_config = {"configurable": {"thread_id": str(run_id)}}
        snapshot = await graph.aget_state(graph_config)
        pending = list(snapshot.next or ())
        state_values = dict(snapshot.values or {})

        summary = summarize_interrupt_state(
            run_id=str(run_id),
            run_status=run.status,
            pending_nodes=pending,
            state_values=state_values,
        )
        # Frozen while awaiting review: cache it so polling and reloads skip the
        # checkpoint read (QA D8). Only cached when the graph is actually paused.
        if pending:
            interrupt_cache.put(str(run_id), run.status, summary)
        return summary

    async def resume_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        action: str,
        conviction: float,
        thesis_override: str | None = None,
        notes: str | None = None,
        actor_user_id: UUID | None = None,
        auto_approved: bool = False,
    ) -> AnalysisRun:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        if run is None or run.org_id != org_id:
            msg = f"Analysis run {run_id} not found for org {org_id}"
            raise ValueError(msg)
        if run.status != "awaiting_review":
            msg = f"Run {run_id} is not awaiting review (status={run.status})"
            raise ValueError(msg)

        resume_input = HumanResumeInput(
            action=action,
            conviction=conviction,
            thesis_override=thesis_override,
            notes=notes,
        )
        graph = await get_or_init_compiled_graph()
        graph_config = {"configurable": {"thread_id": str(run_id)}}
        snapshot = await graph.aget_state(graph_config)
        if not snapshot.next:
            msg = f"Run {run_id} has no pending graph interrupt"
            raise ValueError(msg)
        state_values = dict(snapshot.values or {})
        # The agents' draft next to the submission, so an override is never read as approval.
        provenance = review_provenance(resume_input, state_values)

        redis_client = self._get_redis()
        interrupt_cache.invalidate(str(run_id))
        await self._run_repo.update_status(session, run_id, status="running", org_id=org_id)
        # Who approved the PM decision is part of the run's research record.
        await self._audit_service.record(
            session,
            org_id,
            AuditAction.HITL_REVIEW_SUBMITTED,
            AuditResourceType.ANALYSIS_RUN,
            actor_user_id=actor_user_id,
            resource_id=run_id,
            metadata={
                "action": action,
                "conviction": conviction,
                "thesis_override": thesis_override,
                "notes": notes,
                "auto_approved": auto_approved,
                **provenance,
            },
        )
        if not auto_approved:
            await self._run_repo.merge_config(
                session, run_id, {"review": provenance}, org_id=org_id
            )
        # The PM node below is the longest LLM call in the graph; see execute_run.
        await session.commit()

        human_feedback = build_human_feedback(resume_input)
        final_decision = build_human_final_decision(
            resume_input, state_values, auto_approved=auto_approved
        )
        if auto_approved:
            # Stub/dev auto-resume: no human looked at it, so say so (D9 memo, question 4).
            await self._run_repo.merge_config(
                session, run_id, {"approval": stub_approval(datetime.now(UTC))}, org_id=org_id
            )

        await graph.aupdate_state(
            graph_config,
            {"human_feedback": human_feedback, "final_decision": final_decision},
            as_node="portfolio_manager",
        )

        with trace_analysis_run(
            run_id,
            org_id=org_id,
            ticker=run.ticker_symbol,
            mode=run.mode,
            name="quorum_analysis_resume",
        ) as callbacks:
            result = await graph.ainvoke(None, {**graph_config, "callbacks": callbacks})
            snapshot = await graph.aget_state(graph_config)
            final_values = dict(snapshot.values or result or {})
            final_values.setdefault("stub_mode", state_values.get("stub_mode"))
            return await self._finalize_run(
                session,
                org_id=org_id,
                run=run,
                run_id=run_id,
                final_values=final_values,
                redis_client=redis_client,
                finalization_source=STUB_AUTO_APPROVED if auto_approved else None,
            )

    async def _stream_graph(
        self,
        *,
        session: AsyncSession,
        graph: Any,
        graph_config: dict[str, Any],
        org_id: UUID,
        run_id: UUID,
        initial_state: AgentState | None,
        redis_client: redis.Redis | None,
        step_order: int,
        stop_at_interrupt: bool = True,
    ) -> dict[str, Any]:
        values: dict[str, Any] = dict(initial_state) if initial_state else {}
        stream_input: AgentState | None = initial_state

        while True:
            async for chunk in graph.astream(
                stream_input,
                config=graph_config,
                stream_mode="updates",
            ):
                if isinstance(chunk, tuple) and len(chunk) == 2:
                    chunk = chunk[1]
                if not isinstance(chunk, dict):
                    continue

                for node_name, update in chunk.items():
                    if node_name == "__interrupt__" or not isinstance(update, dict):
                        continue
                    step_order += 1
                    completed_at = await self._persistence.persist_node_update(
                        session,
                        org_id=org_id,
                        run_id=run_id,
                        node_name=node_name,
                        step_order=step_order,
                        update=update,
                    )
                    # Durable before the next node's LLM call — and before the SSE
                    # event, so a client that reacts to it can read the rows.
                    await session.commit()
                    values.update(update)
                    if redis_client is not None:
                        await publish_run_event(
                            redis_client,
                            str(run_id),
                            {
                                "type": "agent_step",
                                "agent": node_name,
                                "step_order": step_order,
                                "status": "completed",
                                "completed_at": iso_utc(completed_at),
                                "transcript": format_agent_step_transcript(node_name, update),
                            },
                        )

            snapshot = await graph.aget_state(graph_config)
            if not snapshot.next:
                break
            if stop_at_interrupt:
                break
            stream_input = None

        final_values = dict(snapshot.values or values)
        final_values["_interrupted"] = bool(snapshot.next)
        final_values["_pending_nodes"] = list(snapshot.next or ())
        final_values["_step_order"] = step_order
        return final_values

    async def _finalize_run(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        run: AnalysisRun,
        run_id: UUID,
        final_values: dict[str, Any],
        redis_client: redis.Redis | None,
        finalization_source: str | None = None,
    ) -> AnalysisRun:
        conviction, cost_usd = extract_run_metrics(final_values)
        tokens = extract_token_usage(final_values)
        await self._run_repo.merge_config(
            session,
            run_id,
            {
                "trust": extract_trust_payload(final_values),
                "llm_routes": extract_llm_routes(final_values),
            },
            org_id=org_id,
        )
        updated = await self._run_repo.update_status(
            session,
            run_id,
            status="completed",
            conviction=conviction,
            cost_usd=cost_usd,
            mode="stub" if final_values.get("stub_mode") else run.mode,
            org_id=org_id,
        )
        final_decision = final_values.get("final_decision")
        rating = _decision_rating(final_decision) if final_decision is not None else None
        decision_id: UUID | None = None
        if final_decision is not None:
            decision_id = await self._memory_service.create_decision_from_run(
                session,
                org_id,
                run_id,
                final_decision,
                ticker=run.ticker_symbol,
            )
        if decision_id is not None:
            await self._record_forecast(
                session, decision_id, final_decision, finalization_source, org_id=org_id
            )
            await self._audit_service.record(
                session,
                org_id,
                AuditAction.DECISION_FINALIZED,
                AuditResourceType.DECISION,
                resource_id=decision_id,
                metadata={
                    "run_id": str(run_id),
                    "ticker": run.ticker_symbol,
                    "action": rating,
                    "conviction": conviction,
                    "finalization_source": finalization_source,
                },
            )
        if updated is not None:
            # Every finalisation, human or machine, gets the thesis-change check (D9). It
            # used to run only straight after the graph paused, when no run is complete.
            await self._alert_service.check_after_finalize(session, org_id, updated)
        log_run_cost(run_id, cost_usd, tokens)
        record_run_output(
            run_id,
            {
                "status": "completed",
                "mode": updated.mode if updated is not None else run.mode,
                "rating": rating,
                "conviction": conviction,
                "confidence_band": final_values.get("confidence_band"),
            },
        )
        await self._billing_service.record_usage(session, org_id, "analysis_run", 1)
        if redis_client is not None:
            await publish_run_event(
                redis_client,
                str(run_id),
                {
                    "type": "run_complete",
                    "status": "completed",
                    "conviction": conviction,
                    "confidence_band": final_values.get("confidence_band"),
                },
            )
        assert updated is not None
        return updated

    async def _record_forecast(
        self,
        session: AsyncSession,
        decision_id: UUID,
        final_decision: object,
        finalization_source: str | None,
        *,
        org_id: UUID,
    ) -> None:
        """Copy the PM's validated ``p_outperform`` (and how it was finalized) to the row."""
        if isinstance(final_decision, dict):
            p = final_decision.get("p_outperform")
            flags = list(final_decision.get("p_outperform_flags") or [])
        else:
            p = getattr(final_decision, "p_outperform", None)
            flags = list(getattr(final_decision, "p_outperform_flags", None) or [])
        await self._decision_repo.set_forecast(
            session,
            decision_id,
            org_id=org_id,
            p_outperform=p,
            flags=flags,
            finalization_source=finalization_source,
        )

    async def auto_finalize_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        *,
        finalization_source: str = FINALIZATION_SOURCE,
        now: datetime | None = None,
    ) -> AnalysisRun:
        """Run the PM node without human review, then finalise.

        Resumes the paused graph with no injected human decision, so the real PM node runs
        and emits its own rating, conviction and ``p_outperform``. Two callers:

        * ``track_record_auto``: the track-record organisation only.
        * ``autopilot_auto_approved``: an autopilot run nobody reviewed within the window
          (QA D9, option a). Writes a ``HITL_REVIEW_SUBMITTED`` audit row with no actor and
          ``auto_approved: true``, and an ``approval`` block on the run for the UI.
        """
        now = now or datetime.now(UTC)
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id, org_id=org_id)
        check_auto_finalize_allowed(
            finalization_source,
            org_id=org_id,
            run_id=run_id,
            run_org_id=run.org_id if run is not None else None,
            run_source=run.source if run is not None else None,
            track_record_org_id=self._settings.track_record_org_id,
        )
        assert run is not None
        if run.status != "awaiting_review":
            msg = f"Run {run_id} is not awaiting review (status={run.status})"
            raise ConflictError(msg)

        redis_client = self._get_redis()
        if not await self._run_repo.claim_status(
            session, run_id, from_status="awaiting_review", to_status="running", org_id=org_id
        ):
            msg = f"Run {run_id} was claimed by another reviewer or sweep"
            raise ConflictError(msg)
        interrupt_cache.invalidate(str(run_id))
        waited = hours_waited(run.review_requested_at, now)
        if finalization_source == AUTOPILOT_AUTO_APPROVED:
            await self._run_repo.merge_config(
                session,
                run_id,
                {
                    "approval": autopilot_approval(
                        hours=waited,
                        window_hours=self._settings.autopilot_auto_approve_hours,
                        now=now,
                    )
                },
                org_id=org_id,
            )
        await session.commit()

        try:
            return await self._run_pm_unreviewed(
                session, org_id, run, finalization_source, waited, redis_client
            )
        except Exception as exc:
            # The run is ours and already "running"; never leave it stuck there.
            await session.rollback()
            await set_org_context(session, org_id)
            await self.fail_run_if_active(
                session, org_id, run_id, f"Auto-finalization failed: {exc}"
            )
            await session.commit()
            raise

    async def _run_pm_unreviewed(
        self,
        session: AsyncSession,
        org_id: UUID,
        run: AnalysisRun,
        finalization_source: str,
        waited: float | None,
        redis_client: redis.Redis | None,
    ) -> AnalysisRun:
        run_id = run.id
        graph = await get_or_init_compiled_graph()
        graph_config = {"configurable": {"thread_id": str(run_id)}}
        snapshot = await graph.aget_state(graph_config)
        if not snapshot.next:
            msg = f"Run {run_id} has no pending graph interrupt"
            raise ValueError(msg)
        state_values = dict(snapshot.values or {})

        with trace_analysis_run(
            run_id,
            org_id=org_id,
            ticker=run.ticker_symbol,
            mode=run.mode,
            name=f"quorum_analysis_{finalization_source}",
        ) as callbacks:
            result = await graph.ainvoke(None, {**graph_config, "callbacks": callbacks})
            snapshot = await graph.aget_state(graph_config)
            final_values = dict(snapshot.values or result or {})
            final_values.setdefault("stub_mode", state_values.get("stub_mode"))
            if finalization_source == AUTOPILOT_AUTO_APPROVED:
                await self._audit_auto_approval(session, org_id, run_id, final_values, waited)
            return await self._finalize_run(
                session,
                org_id=org_id,
                run=run,
                run_id=run_id,
                final_values=final_values,
                redis_client=redis_client,
                finalization_source=finalization_source,
            )

    async def _audit_auto_approval(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        final_values: dict[str, Any],
        waited: float | None,
    ) -> None:
        """The review row for a decision no human approved: no actor, ``auto_approved``."""
        final_decision = final_values.get("final_decision")
        conviction, _ = extract_run_metrics(final_values)
        await self._audit_service.record(
            session,
            org_id,
            AuditAction.HITL_REVIEW_SUBMITTED,
            AuditResourceType.ANALYSIS_RUN,
            actor_user_id=None,
            resource_id=run_id,
            metadata={
                "action": _decision_rating(final_decision) if final_decision else None,
                "conviction": conviction,
                "thesis_override": None,
                "notes": None,
                "auto_approved": True,
                "approval": AUTOPILOT_AUTO_APPROVED,
                "hours_waited": waited,
                "window_hours": self._settings.autopilot_auto_approve_hours,
            },
        )


def _decision_rating(final_decision: object) -> str:
    if isinstance(final_decision, dict):
        return str(final_decision.get("rating") or final_decision.get("action") or "unknown")
    rating = getattr(final_decision, "rating", None)
    return str(rating or "unknown")
