"""Analysis run orchestration — create, execute LangGraph, persist claims/steps/debates."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import redis.asyncio as redis
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.agents.graph_runtime import get_runtime_compiled_graph, init_analysis_graph_runtime
from quorum.agents.llm_gateway import stub_mode_enabled
from quorum.agents.state import AgentState, ClaimOutput, DebateRound, EvidenceItem, FinalDecision
from quorum.agents.stream import publish_run_event
from quorum.config import Settings, get_settings
from quorum.domain.models import AnalysisRun, Claim, Evidence
from quorum.infra.db import set_org_context
from quorum.infra.redis_client import get_redis
from quorum.infra.telemetry import log_run_cost, trace_analysis_run
from quorum.repositories.agent_step import AgentStepRepository
from quorum.repositories.analysis_run import AnalysisRunRepository
from quorum.repositories.claim import ClaimRepository
from quorum.repositories.debate import DebateRepository
from quorum.repositories.evidence import EvidenceRepository
from quorum.services.memory_service import MemoryService

logger = logging.getLogger(__name__)

_RESEARCHER_AGENTS = frozenset({"bull_researcher", "bear_researcher"})
_RISK_AGENTS = frozenset({"risk_aggressive", "risk_conservative", "risk_neutral"})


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
        redis_client: redis.Redis | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._run_repo = run_repo or AnalysisRunRepository()
        self._claim_repo = claim_repo or ClaimRepository()
        self._step_repo = step_repo or AgentStepRepository()
        self._debate_repo = debate_repo or DebateRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._memory_service = memory_service or MemoryService()
        self._settings = settings or get_settings()
        self._redis = redis_client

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
    ) -> tuple[UUID, str]:
        await set_org_context(session, org_id)
        run_config = dict(config or {})
        prompt_version = str(run_config.pop("prompt_version", "v1"))
        mode = "stub" if stub_mode_enabled() else "live"
        run = await self._run_repo.create(
            session,
            org_id=org_id,
            ticker_symbol=ticker,
            config=run_config,
            prompt_version=prompt_version,
            mode=mode,
            run_id=run_id or uuid4(),
        )
        return run.id, run.status

    async def execute_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> AnalysisRun:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id)
        if run is None or run.org_id != org_id:
            msg = f"Analysis run {run_id} not found for org {org_id}"
            raise ValueError(msg)

        await self._run_repo.update_status(session, run_id, status="running")
        await session.flush()

        redis_client = self._get_redis()
        step_order = 0

        try:
            with trace_analysis_run(run_id):
                graph = await self._get_graph()
                evidence_rows = await self._evidence_repo.list_for_ticker(
                    session,
                    org_id,
                    run.ticker_symbol,
                )
                lessons_context = await self._memory_service.retrieve_relevant_lessons(
                    session,
                    org_id,
                    run.ticker_symbol,
                )
                initial_state = self._build_initial_state(
                    run, evidence_rows, lessons_context=lessons_context
                )
                graph_config = {"configurable": {"thread_id": str(run_id)}}

                final_values = await self._stream_graph(
                    session=session,
                    graph=graph,
                    graph_config=graph_config,
                    org_id=org_id,
                    run_id=run_id,
                    initial_state=initial_state,
                    redis_client=redis_client,
                    step_order=step_order,
                )
                step_order = final_values.get("_step_order", step_order)

                conviction, cost_usd = self._extract_run_metrics(final_values)
                tokens = self._extract_token_usage(final_values)
                updated = await self._run_repo.update_status(
                    session,
                    run_id,
                    status="completed",
                    conviction=conviction,
                    cost_usd=cost_usd,
                    mode="stub" if final_values.get("stub_mode") else run.mode,
                )
                final_decision = final_values.get("final_decision")
                if final_decision is not None:
                    await self._memory_service.create_decision_from_run(
                        session,
                        org_id,
                        run_id,
                        final_decision,
                        ticker=run.ticker_symbol,
                    )
                log_run_cost(run_id, cost_usd, tokens)
                if redis_client is not None:
                    await publish_run_event(
                        redis_client,
                        str(run_id),
                        {"type": "run_complete", "status": "completed", "conviction": conviction},
                    )
                assert updated is not None
                return updated
        except Exception as exc:
            logger.exception("execute_run failed run_id=%s", run_id)
            await self._run_repo.update_status(
                session,
                run_id,
                status="failed",
                error_message=str(exc),
            )
            if redis_client is not None:
                await publish_run_event(
                    redis_client,
                    str(run_id),
                    {"type": "run_failed", "status": "failed", "error": str(exc)},
                )
            raise

    async def get_run(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> AnalysisRun | None:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id)
        if run is None or run.org_id != org_id:
            return None
        return run

    async def list_claims(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
    ) -> list[Claim]:
        await set_org_context(session, org_id)
        run = await self._run_repo.get_by_id(session, run_id)
        if run is None or run.org_id != org_id:
            return []
        return await self._claim_repo.list_by_run(session, run_id)

    async def _get_graph(self) -> Any:
        try:
            return get_runtime_compiled_graph()
        except RuntimeError:
            await init_analysis_graph_runtime()
            return get_runtime_compiled_graph()

    async def _stream_graph(
        self,
        *,
        session: AsyncSession,
        graph: Any,
        graph_config: dict[str, Any],
        org_id: UUID,
        run_id: UUID,
        initial_state: AgentState,
        redis_client: redis.Redis | None,
        step_order: int,
    ) -> dict[str, Any]:
        values: dict[str, Any] = dict(initial_state)
        stream_input: AgentState | None = initial_state

        while True:
            async for chunk in graph.astream(
                stream_input,
                config=graph_config,
                stream_mode="updates",
            ):
                for node_name, update in chunk.items():
                    step_order += 1
                    await self._persist_node_update(
                        session,
                        org_id=org_id,
                        run_id=run_id,
                        node_name=node_name,
                        step_order=step_order,
                        update=update,
                    )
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
                            },
                        )

            snapshot = await graph.aget_state(graph_config)
            if not snapshot.next:
                break
            stream_input = None

        final_values = dict(snapshot.values or values)
        final_values["_step_order"] = step_order
        return final_values

    async def _persist_node_update(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        run_id: UUID,
        node_name: str,
        step_order: int,
        update: dict[str, Any],
    ) -> None:
        await self._step_repo.append_step(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            agent_name=node_name,
            step_order=step_order,
            output=_serialize_update(update),
        )

        for claim_output in _parse_claims(update.get("claims")):
            await self._persist_claim(session, org_id, run_id, claim_output)

        for debate_round in _parse_debate_rounds(update.get("debate_transcripts")):
            await self._persist_debate_round(session, org_id, run_id, node_name, debate_round)
            for claim_output in debate_round.claims:
                await self._persist_claim(session, org_id, run_id, claim_output)

    async def _persist_claim(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        claim_output: ClaimOutput,
    ) -> None:
        row = Claim(
            org_id=org_id,
            analysis_run_id=run_id,
            agent=claim_output.agent,
            text=claim_output.text,
            stance=claim_output.stance,
            confidence=claim_output.confidence,
        )
        created = await self._claim_repo.create_batch(session, [row])
        evidence_ids = [
            parsed
            for eid in claim_output.evidence_ids
            if (parsed := _parse_uuid(eid)) is not None
        ]
        if created and evidence_ids:
            await self._claim_repo.link_evidence(session, created[0].id, evidence_ids)

    async def _persist_debate_round(
        self,
        session: AsyncSession,
        org_id: UUID,
        run_id: UUID,
        node_name: str,
        debate_round: DebateRound,
    ) -> None:
        debate_type = _debate_type_for_node(node_name, debate_round.agent)
        await self._debate_repo.append_transcript(
            session,
            org_id=org_id,
            analysis_run_id=run_id,
            debate_type=debate_type,
            round=debate_round.round_number,
            speaker=debate_round.agent,
            content=debate_round.summary,
        )

    @staticmethod
    def _build_initial_state(
        run: AnalysisRun,
        evidence_rows: list[Evidence],
        *,
        lessons_context: list[str] | None = None,
    ) -> AgentState:
        config = run.config or {}
        evidence_items = [
            EvidenceItem(
                id=str(row.id),
                source_type=row.source_type,
                source_ref=row.source_ref,
                content=row.content,
                span=row.span,
            )
            for row in evidence_rows
        ]
        merged_lessons = list(lessons_context or []) + list(config.get("lessons_context") or [])
        return {
            "run_id": str(run.id),
            "org_id": str(run.org_id),
            "ticker": run.ticker_symbol,
            "trade_date": str(config.get("trade_date") or date.today().isoformat()),
            "evidence": evidence_items,
            "claims": [],
            "debate_transcripts": [],
            "debate_rounds": 0,
            "max_debate_rounds": int(config.get("max_debate_rounds", 2)),
            "risk_rounds": 0,
            "max_risk_rounds": int(config.get("max_risk_rounds", 1)),
            "lessons_context": merged_lessons,
            "llm_cost_usd": 0.0,
            "stub_mode": stub_mode_enabled(),
            "messages": [],
            "current_agent": "",
        }

    @staticmethod
    def _extract_run_metrics(final_values: dict[str, Any]) -> tuple[float | None, float | None]:
        conviction: float | None = None
        final_decision = final_values.get("final_decision")
        if isinstance(final_decision, FinalDecision):
            conviction = final_decision.conviction
        elif isinstance(final_decision, dict):
            raw = final_decision.get("conviction")
            conviction = float(raw) if raw is not None else None
        cost_raw = final_values.get("llm_cost_usd")
        cost_usd = float(cost_raw) if cost_raw is not None else None
        return conviction, cost_usd

    @staticmethod
    def _extract_token_usage(final_values: dict[str, Any]) -> int | None:
        raw = final_values.get("llm_total_tokens")
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None


def _debate_type_for_node(node_name: str, speaker: str) -> str:
    if node_name in _RISK_AGENTS or speaker.startswith("risk_"):
        return "risk"
    researcher_speakers = ("bull", "bear", "bull_researcher", "bear_researcher")
    if node_name in _RESEARCHER_AGENTS or speaker in researcher_speakers:
        return "researcher"
    return "researcher"


def _parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_claims(raw: Any) -> list[ClaimOutput]:
    if not raw:
        return []
    claims: list[ClaimOutput] = []
    for item in raw:
        if isinstance(item, ClaimOutput):
            claims.append(item)
        elif isinstance(item, dict):
            claims.append(ClaimOutput.model_validate(item))
    return claims


def _parse_debate_rounds(raw: Any) -> list[DebateRound]:
    if not raw:
        return []
    rounds: list[DebateRound] = []
    for item in raw:
        if isinstance(item, DebateRound):
            rounds.append(item)
        elif isinstance(item, dict):
            rounds.append(DebateRound.model_validate(item))
    return rounds


def _serialize_update(update: dict[str, Any]) -> dict[str, Any]:
    return {key: _serialize_value(value) for key, value in update.items()}


def _serialize_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize_value(item) for key, item in value.items()}
    return value
