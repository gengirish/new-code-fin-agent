"""API-key bearer authentication and scope enforcement (REST)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
import pytest_asyncio
from httpx import AsyncClient
from quorum.domain.enums import Role
from quorum.domain.models import ApiKey, Membership, Organization, UsageRecord, User
from quorum.domain.scopes import expand_scopes
from quorum.infra.db import set_org_context
from quorum.services.api_key_service import ApiKeyService
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api_key_helpers import bearer, issue_key, seed_completed_run
from tests.conftest import dev_auth_header

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

RUNS = "/api/v1/analysis/runs"
JOURNAL = "/api/v1/journal/decisions"
KEYS = "/api/v1/keys"


async def test_legacy_read_scope_expands_to_all_read_scopes() -> None:
    assert expand_scopes(["read"]) >= {"runs:read", "journal:read", "evidence:read"}
    assert "runs:write" not in expand_scopes(["read"])


@pytest_asyncio.fixture
async def seeded(
    session_factory: async_sessionmaker[AsyncSession], org_a: Organization
) -> dict[str, UUID]:
    return await seed_completed_run(session_factory, org_a)


async def test_key_authenticates_and_reads_runs(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    key_id, raw = await issue_key(session_factory, org_a, ["runs:read"])
    response = await async_client.get(f"{RUNS}/{seeded['run_id']}", headers=bearer(raw))
    assert response.status_code == 200
    assert response.json()["ticker_symbol"] == "NVDA"

    # last_used_at and one usage row were recorded under the key's own org.
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        key = (await session.execute(select(ApiKey).where(ApiKey.id == key_id))).scalar_one()
        assert key.last_used_at is not None
        usage = (
            (
                await session.execute(
                    select(UsageRecord).where(
                        UsageRecord.org_id == org_a.id, UsageRecord.metric == "api_call"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(usage) == 1


async def test_legacy_read_key_can_read_runs_and_journal(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    seeded: dict[str, UUID],
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["read"])
    assert (await async_client.get(RUNS, headers=bearer(raw))).status_code == 200
    assert (await async_client.get(JOURNAL, headers=bearer(raw))).status_code == 200


async def test_key_from_other_org_cannot_see_runs(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_b: Organization,
    seeded: dict[str, UUID],
) -> None:
    _, raw_b = await issue_key(session_factory, org_b, ["read"])
    listing = await async_client.get(RUNS, headers=bearer(raw_b))
    assert listing.status_code == 200
    assert listing.json()["total"] == 0
    detail = await async_client.get(f"{RUNS}/{seeded['run_id']}", headers=bearer(raw_b))
    assert detail.status_code == 404


async def test_revoked_key_is_rejected(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
    membership_a: Membership,
) -> None:
    key_id, raw = await issue_key(session_factory, org_a, ["read"])
    assert (await async_client.get(RUNS, headers=bearer(raw))).status_code == 200
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await ApiKeyService().revoke_key(
            session, key_id=key_id, org_id=org_a.id, actor_user_id=user_a.id
        )
        await session.commit()
    assert (await async_client.get(RUNS, headers=bearer(raw))).status_code == 401


async def test_expired_unknown_and_malformed_keys_are_rejected(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["read"])
    assert (await async_client.get(RUNS, headers=bearer(raw + "x"))).status_code == 401
    assert (await async_client.get(RUNS, headers=bearer("quorum_nope"))).status_code == 401
    assert (await async_client.get(RUNS, headers=bearer("garbage"))).status_code == 401
    assert (await async_client.get(RUNS)).status_code == 401


async def test_missing_scope_is_403(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    _, runs_only = await issue_key(session_factory, org_a, ["runs:read"])
    resp = await async_client.get(JOURNAL, headers=bearer(runs_only))
    assert resp.status_code == 403
    assert "journal:read" in resp.json()["detail"]

    # A read key cannot create runs.
    _, read_key = await issue_key(session_factory, org_a, ["read"])
    post = await async_client.post(RUNS, json={"ticker": "NVDA"}, headers=bearer(read_key))
    assert post.status_code == 403
    assert "runs:write" in post.json()["detail"]


async def test_runs_write_key_creates_run(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    monkeypatch: pytest.MonkeyPatch,
    analysis_stub_env: None,
) -> None:
    async def fake_enqueue(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr("quorum.api.v1.analysis.enqueue_analysis_job", fake_enqueue)
    _, raw = await issue_key(session_factory, org_a, ["runs:write"])
    response = await async_client.post(RUNS, json={"ticker": "AAPL"}, headers=bearer(raw))
    assert response.status_code == 202


async def test_keys_cannot_reach_unscoped_endpoints(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    _, raw = await issue_key(session_factory, org_a, ["read", "runs:write"])
    # Key management, HITL resume/interrupt and billing are Clerk-only.
    assert (await async_client.get(KEYS, headers=bearer(raw))).status_code == 403
    assert (
        await async_client.get(
            "/api/v1/analysis/runs/00000000-0000-0000-0000-000000000001/interrupt",
            headers=bearer(raw),
        )
    ).status_code == 403
    assert (
        await async_client.post(
            "/api/v1/analysis/runs/00000000-0000-0000-0000-000000000001/resume",
            json={"action": "buy", "conviction": 0.5},
            headers=bearer(raw),
        )
    ).status_code == 403


async def test_clerk_dev_token_path_unchanged(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
    seeded: dict[str, UUID],
) -> None:
    headers = dev_auth_header(org_a.id, Role.VIEWER, user_a.email, user_id=user_a_clerk_sub)
    assert (await async_client.get(RUNS, headers=headers)).status_code == 200
    assert (await async_client.get(JOURNAL, headers=headers)).status_code == 200
    # Viewers still cannot create runs (role guard), keys notwithstanding.
    post = await async_client.post(RUNS, json={"ticker": "NVDA"}, headers=headers)
    assert post.status_code == 403


async def test_create_key_rejects_unknown_scope(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(org_a.id, Role.ADMIN, user_a.email, user_id=user_a_clerk_sub)
    bad = await async_client.post(KEYS, json={"name": "k", "scopes": ["root"]}, headers=headers)
    assert bad.status_code == 422
    ok = await async_client.post(
        KEYS, json={"name": "k", "scopes": ["runs:read", "evidence:read"]}, headers=headers
    )
    assert ok.status_code == 201


async def test_lookup_works_under_forced_rls_without_org_context(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    """The pre-auth lookup must work for a role that does not bypass RLS."""
    role = "quorum_apikey_probe"
    async with session_factory() as session:
        await session.execute(
            text(
                f"""
                DO $$ BEGIN
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                        CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS;
                    END IF;
                END $$
                """
            )
        )
        await session.execute(text(f"GRANT SELECT, UPDATE ON api_keys TO {role}"))
        await session.execute(text(f"GRANT SELECT, INSERT ON usage_records TO {role}"))
        await session.commit()

    _, raw = await issue_key(session_factory, org_a, ["read"])
    from quorum.services.api_key_service import hash_api_key

    async with session_factory() as session:
        await session.execute(text(f"SET LOCAL ROLE {role}"))
        # No hash set: the row is invisible.
        assert (await session.execute(select(ApiKey))).scalars().all() == []
        from quorum.infra.db import set_api_key_lookup

        await set_api_key_lookup(session, hash_api_key(raw))
        found = (await session.execute(select(ApiKey))).scalars().all()
        assert len(found) == 1 and found[0].org_id == org_a.id
        # The policy is read-only.
        await session.execute(text("RESET ROLE"))


async def test_last_used_not_restamped_within_resolution(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    key_id, raw = await issue_key(session_factory, org_a, ["read"])
    await async_client.get(RUNS, headers=bearer(raw))
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        first = (
            await session.execute(select(ApiKey.last_used_at).where(ApiKey.id == key_id))
        ).scalar_one()
    await async_client.get(RUNS, headers=bearer(raw))
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        second = (
            await session.execute(select(ApiKey.last_used_at).where(ApiKey.id == key_id))
        ).scalar_one()
    assert first == second
    assert first <= datetime.now(UTC)
