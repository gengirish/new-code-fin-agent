"""Helpers shared by the API-key auth and MCP tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from quorum.domain.models import (
    AnalysisRun,
    Claim,
    ClaimEvidence,
    DebateTranscript,
    Decision,
    Evidence,
    Organization,
)
from quorum.infra.db import set_org_context
from quorum.services.api_key_service import ApiKeyService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def issue_key(
    session_factory: async_sessionmaker[AsyncSession],
    org: Organization,
    scopes: list[str],
    *,
    name: str = "test-key",
) -> tuple[UUID, str]:
    async with session_factory() as session:
        await set_org_context(session, org.id)
        key, raw = await ApiKeyService().create_key(
            session, org_id=org.id, actor_user_id=None, name=name, scopes=scopes
        )
        await session.commit()
        return key.id, raw


def bearer(raw_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {raw_key}"}


async def seed_completed_run(
    session_factory: async_sessionmaker[AsyncSession],
    org: Organization,
    *,
    ticker: str = "NVDA",
) -> dict[str, UUID]:
    """A finished run with one claim -> evidence link, a debate, and a decision."""
    async with session_factory() as session:
        await set_org_context(session, org.id)
        run = AnalysisRun(
            org_id=org.id,
            ticker_symbol=ticker,
            status="completed",
            mode="stub",
            prompt_version="v1",
            conviction=0.72,
            config={"trust": {"confidence_band": "medium", "aggregate_credibility": 0.6}},
        )
        session.add(run)
        await session.flush()
        evidence = Evidence(
            org_id=org.id,
            analysis_run_id=run.id,
            source_type="sec_filing",
            source_ref="https://www.sec.gov/Archives/example-10k",
            span="p.12",
            content="Data-center revenue grew 120% year over year.",
            metadata_={},
        )
        session.add(evidence)
        claim = Claim(
            org_id=org.id,
            analysis_run_id=run.id,
            agent="fundamentals_analyst",
            text="Data-center revenue is accelerating.",
            stance="bullish",
            confidence=0.8,
        )
        session.add(claim)
        await session.flush()
        session.add(ClaimEvidence(claim_id=claim.id, evidence_id=evidence.id))
        session.add_all(
            [
                DebateTranscript(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    debate_type="researcher",
                    round=1,
                    speaker="bull",
                    content="Bull case: demand outstrips supply.",
                ),
                DebateTranscript(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    debate_type="researcher",
                    round=1,
                    speaker="bear",
                    content="Bear case: customer concentration.",
                ),
                DebateTranscript(
                    org_id=org.id,
                    analysis_run_id=run.id,
                    debate_type="risk",
                    round=1,
                    speaker="risk_conservative",
                    content="Risk: valuation leaves no margin.",
                ),
            ]
        )
        decision = Decision(
            id=uuid4(),
            org_id=org.id,
            analysis_run_id=run.id,
            ticker=ticker,
            action="buy",
            conviction=0.72,
            thesis_summary="Buy on accelerating data-center demand.",
            dissent_summary="Bear: customer concentration.",
            decided_at=datetime.now(UTC),
        )
        session.add(decision)
        await session.commit()
        return {
            "run_id": run.id,
            "evidence_id": evidence.id,
            "claim_id": claim.id,
            "decision_id": decision.id,
        }
