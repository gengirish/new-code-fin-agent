"""Bring-your-own-credentials data connections: API, RLS, cache isolation, e2e."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from quorum.config import Settings, get_settings
from quorum.domain.enums import AuditAction, Role
from quorum.domain.models import Evidence, Organization, OrgDataConnection
from quorum.infra.db import set_org_context
from quorum.infra.redis_client import get_redis, ping_redis
from quorum.infra.secrets_crypto import generate_master_key
from quorum.ingestion.base import SourceItem, SourceResult
from quorum.ingestion.credentialed import (
    CredentialedSource,
    CredentialField,
    SourceCredentials,
)
from quorum.ingestion.mock_vendor import MockVendorSource
from quorum.ingestion.orchestrator import ResilientIngestionOrchestrator
from quorum.ingestion.registry import credentialed_sources
from quorum.services.data_connection_service import DataConnectionService
from quorum.services.ingestion_service import IngestionService
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header

pytestmark = pytest.mark.integration

BASE = "/api/v1/data-connections"
SECRET = "mock-valid-SECRETVALUE-abcd1234"
_PROBE_ROLE = "quorum_rls_probe"


@pytest.fixture
def connection_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A generated test master key and the opt-in mock vendor."""
    monkeypatch.setenv("DATA_CONNECTION_KEY", generate_master_key())
    monkeypatch.setenv("QUORUM_MOCK_VENDOR", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _headers(org: Organization, role: Role, sub: UUID | None = None) -> dict[str, str]:
    return dev_auth_header(org.id, role, "admin@test.quorum", user_id=sub)


# --- API: never returns secrets, RBAC, audit ---------------------------------


@pytest.mark.asyncio
async def test_connect_list_test_disconnect_never_returns_secret(
    connection_env: None,
    async_client: AsyncClient,
    org_a: Organization,
    user_a_clerk_sub: UUID,
    membership_a: object,
) -> None:
    headers = _headers(org_a, Role.ADMIN, user_a_clerk_sub)

    vendors = await async_client.get(f"{BASE}/vendors", headers=headers)
    assert vendors.status_code == 200
    by_key = {v["vendor"]: v for v in vendors.json()}
    assert by_key["mock_vendor"]["available"] and by_key["mock_vendor"]["demo"]
    assert not by_key["quartr"]["available"]

    put = await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"api_key": SECRET}}
    )
    assert put.status_code == 200, put.text
    body = put.json()
    assert body["status"] == "connected"
    assert body["hints"]["api_key"].endswith(SECRET[-4:])

    listing = await async_client.get(BASE, headers=headers)
    tested = await async_client.post(f"{BASE}/mock_vendor/test", headers=headers)
    audit = await async_client.get("/api/v1/admin/audit-log", headers=headers)
    assert tested.json() == {"ok": True, "status": "connected", "error": None}
    for response in (put, listing, tested, audit):
        assert SECRET not in response.text
        assert "SECRETVALUE" not in response.text
    assert len(listing.json()) == 1

    actions = {row["action"] for row in audit.json()}
    assert {
        AuditAction.DATA_CONNECTION_CONNECTED,
        AuditAction.DATA_CONNECTION_TESTED,
    } <= actions

    gone = await async_client.delete(f"{BASE}/mock_vendor", headers=headers)
    assert gone.status_code == 204
    assert (await async_client.get(BASE, headers=headers)).json() == []
    assert (await async_client.delete(f"{BASE}/mock_vendor", headers=headers)).status_code == 404
    audit = await async_client.get("/api/v1/admin/audit-log", headers=headers)
    assert AuditAction.DATA_CONNECTION_DISCONNECTED in {r["action"] for r in audit.json()}
    assert SECRET not in audit.text


@pytest.mark.asyncio
async def test_stored_credential_is_ciphertext(
    connection_env: None,
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a_clerk_sub: UUID,
    membership_a: object,
) -> None:
    headers = _headers(org_a, Role.ADMIN, user_a_clerk_sub)
    await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"api_key": SECRET}}
    )
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        row = (
            await session.execute(
                select(OrgDataConnection).where(OrgDataConnection.org_id == org_a.id)
            )
        ).scalar_one()
        assert SECRET.encode() not in bytes(row.encrypted_credential)
        assert SECRET not in str(row.config)
        assert row.key_version == 1


@pytest.mark.asyncio
async def test_bad_credentials_rejected_and_not_stored(
    connection_env: None,
    async_client: AsyncClient,
    org_a: Organization,
    user_a_clerk_sub: UUID,
    membership_a: object,
) -> None:
    headers = _headers(org_a, Role.ADMIN, user_a_clerk_sub)
    bad = await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"api_key": "nope-123456"}}
    )
    assert bad.status_code == 400
    assert "nope-123456" not in bad.text
    wrong_fields = await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"token": "x"}}
    )
    assert wrong_fields.status_code == 400
    unknown = await async_client.put(
        f"{BASE}/quartr", headers=headers, json={"credentials": {"api_key": SECRET}}
    )
    assert unknown.status_code == 404
    assert (await async_client.get(BASE, headers=headers)).json() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [Role.ANALYST, Role.VIEWER, Role.MANAGER])
async def test_non_admin_cannot_connect_or_list(
    connection_env: None,
    async_client: AsyncClient,
    org_a: Organization,
    role: Role,
) -> None:
    headers = _headers(org_a, role)
    put = await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"api_key": SECRET}}
    )
    assert put.status_code == 403
    assert (await async_client.get(BASE, headers=headers)).status_code == 403
    assert (await async_client.post(f"{BASE}/mock_vendor/test", headers=headers)).status_code == 403
    assert (await async_client.delete(f"{BASE}/mock_vendor", headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_missing_master_key_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    async_client: AsyncClient,
    org_a: Organization,
    user_a_clerk_sub: UUID,
    membership_a: object,
) -> None:
    monkeypatch.delenv("DATA_CONNECTION_KEY", raising=False)
    monkeypatch.setenv("QUORUM_MOCK_VENDOR", "1")
    get_settings.cache_clear()
    headers = _headers(org_a, Role.ADMIN, user_a_clerk_sub)
    put = await async_client.put(
        f"{BASE}/mock_vendor", headers=headers, json={"credentials": {"api_key": SECRET}}
    )
    assert put.status_code == 503
    assert SECRET not in put.text


def test_mock_vendor_never_registered_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    prod = Settings(app_env="production", enable_mock_vendor=True)
    assert credentialed_sources(prod) == []
    dev = Settings(app_env="development", enable_mock_vendor=True)
    assert [s.source_type for s in credentialed_sources(dev)] == ["mock_vendor"]
    assert credentialed_sources(Settings(app_env="development")) == []


# --- RLS --------------------------------------------------------------------


@pytest_asyncio.fixture
async def probe_role(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await session.execute(
            text(
                f"""
                DO $$ BEGIN
                    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{_PROBE_ROLE}') THEN
                        CREATE ROLE {_PROBE_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
                    END IF;
                END $$
                """
            )
        )
        await session.execute(text(f"GRANT SELECT ON org_data_connections TO {_PROBE_ROLE}"))
        await session.commit()


@pytest.mark.asyncio
async def test_connections_are_isolated_between_orgs(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    probe_role: None,
) -> None:
    for org in (org_a, org_b):
        async with session_factory() as session:
            await set_org_context(session, org.id)
            session.add(
                OrgDataConnection(
                    org_id=org.id,
                    vendor="mock_vendor",
                    encrypted_credential=b"x" * 80,
                )
            )
            await session.commit()

    for org, other in ((org_a, org_b), (org_b, org_a)):
        async with session_factory() as session:
            await set_org_context(session, org.id)
            await session.execute(text(f"SET LOCAL ROLE {_PROBE_ROLE}"))
            rows = list((await session.execute(select(OrgDataConnection))).scalars())
        assert [r.org_id for r in rows] == [org.id]
        assert other.id not in {r.org_id for r in rows}

    # Without any org context nothing is visible at all.
    async with session_factory() as session:
        await session.execute(text(f"SET LOCAL ROLE {_PROBE_ROLE}"))
        assert list((await session.execute(select(OrgDataConnection))).scalars()) == []


@pytest.mark.asyncio
async def test_cannot_write_connection_for_another_org(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
    probe_role: None,
) -> None:
    from sqlalchemy.exc import DBAPIError

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await session.execute(text(f"GRANT INSERT ON org_data_connections TO {_PROBE_ROLE}"))
        await session.execute(text(f"SET LOCAL ROLE {_PROBE_ROLE}"))
        session.add(
            OrgDataConnection(org_id=org_b.id, vendor="mock_vendor", encrypted_credential=b"x" * 80)
        )
        with pytest.raises(DBAPIError):
            await session.flush()


# --- Per-org cache isolation (plan 5.2 rule 1) --------------------------------


class _CountingSource(CredentialedSource):
    """Returns content derived from the caller's credentials, so cross-serving is visible."""

    source_type = "counting_vendor"
    display_name = "Counting"
    credential_fields = (CredentialField(name="api_key", label="API key"),)

    def __init__(self) -> None:
        self.calls = 0

    async def test_connection(self, credentials) -> None:  # type: ignore[no-untyped-def]
        return None

    async def fetch_with_credentials(
        self, ticker: str, *, credentials: SourceCredentials, since: datetime | None = None
    ) -> SourceResult:
        self.calls += 1
        item = SourceItem(
            source_ref=f"counting:{ticker}",
            span="p1",
            content=f"licensed text for {credentials.org_id}",
        )
        return self.label_result(SourceResult(items=[item], fetched_at=datetime.now(UTC)))


@pytest.mark.asyncio
async def test_licensed_cache_never_crosses_orgs() -> None:
    settings = get_settings()
    if not await ping_redis(settings):
        pytest.skip("Redis unavailable")
    ticker = f"ZZ{uuid4().hex[:6]}".upper()
    org_a, org_b = uuid4(), uuid4()
    source = _CountingSource()
    orch = ResilientIngestionOrchestrator(settings=settings)
    orch.register(source)
    creds = {"counting_vendor": {"api_key": "k"}}

    try:
        a1 = await orch.fetch_ticker(ticker, ["counting_vendor"], org_id=org_a, credentials=creds)
        b1 = await orch.fetch_ticker(ticker, ["counting_vendor"], org_id=org_b, credentials=creds)
        a2 = await orch.fetch_ticker(ticker, ["counting_vendor"], org_id=org_a, credentials=creds)
    finally:
        redis = get_redis(settings)
        async for key in redis.scan_iter(match=f"ingestion:*{ticker}*"):
            await redis.delete(key)

    out_a1, out_b1, out_a2 = (r.by_source["counting_vendor"] for r in (a1, b1, a2))
    assert source.calls == 2  # B did not get A's cached payload
    assert not out_b1.from_cache
    assert str(org_a) in out_a1.items[0].content
    assert str(org_b) in out_b1.items[0].content
    assert str(org_a) not in out_b1.items[0].content
    assert out_a2.from_cache and str(org_a) in out_a2.items[0].content
    assert out_a1.licensed and out_b1.licensed


@pytest.mark.asyncio
async def test_credentialed_source_without_credentials_is_not_fetched() -> None:
    source = _CountingSource()
    orch = ResilientIngestionOrchestrator(settings=get_settings())
    orch.register(source)
    for kwargs in ({}, {"org_id": uuid4()}, {"org_id": uuid4(), "credentials": {}}):
        result = await orch.fetch_ticker("AAPL", ["counting_vendor"], **kwargs)
        assert result.by_source["counting_vendor"].error == "vendor_not_connected"
    assert source.calls == 0


def test_public_cache_keys_are_unchanged_and_org_keys_differ() -> None:
    from quorum.ingestion.cache import RedisCache

    cache = RedisCache(client=None)  # type: ignore[arg-type]
    public = cache.make_key("news", "aapl", "2026-01-01")
    assert public == "ingestion:news:AAPL:2026-01-01"
    a, b = uuid4(), uuid4()
    assert cache.make_key("v", "aapl", "d", a) != cache.make_key("v", "aapl", "d", b)
    assert cache.make_key("v", "aapl", "d", a) != cache.make_key("v", "aapl", "d")


# --- Mock vendor end to end through ingestion --------------------------------


@pytest.mark.asyncio
async def test_mock_vendor_end_to_end_through_ingestion(
    connection_env: None,
    ingestion_stub_env: None,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    org_b: Organization,
) -> None:
    settings = get_settings()
    if not await ping_redis(settings):
        pytest.skip("Redis unavailable")
    connections = DataConnectionService(settings=settings)
    ticker = f"MV{uuid4().hex[:5]}".upper()

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await connections.connect(
            session,
            org_id=org_a.id,
            actor_user_id=None,
            vendor="mock_vendor",
            credentials={"api_key": SECRET},
        )
        await session.commit()

    service = IngestionService(data_connections=connections)
    redis = get_redis(settings)
    try:
        # Org A (connected) gets licensed evidence labeled with the vendor.
        async with session_factory() as session:
            run_a = await service.ingest_ticker(session, org_a.id, ticker, ["mock_vendor"])
            await session.commit()
        # Org B has no connection: nothing is fetched, even though A just cached it.
        async with session_factory() as session:
            run_b = await service.ingest_ticker(session, org_b.id, ticker, ["mock_vendor"])
            await session.commit()
    finally:
        async for key in redis.scan_iter(match=f"ingestion:*{ticker}*"):
            await redis.delete(key)

    assert run_a.status == "completed", run_a.stats
    assert run_b.status == "failed"
    assert run_b.stats["sources"]["mock_vendor"]["error"] == "vendor_not_connected"

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        rows = list(
            (await session.execute(select(Evidence).where(Evidence.run_id == run_a.id))).scalars()
        )
        assert [r.source_type for r in rows] == ["mock_vendor"]
        assert rows[0].metadata_["vendor"] == "mock_vendor"
        assert rows[0].metadata_["licensed"] is True
        assert rows[0].metadata_["stub"] is True  # demo data stays labeled synthetic
        assert "MOCK VENDOR" in rows[0].content
        assert SECRET not in rows[0].content and SECRET not in str(rows[0].metadata_)

        conn = (
            await session.execute(
                select(OrgDataConnection).where(OrgDataConnection.org_id == org_a.id)
            )
        ).scalar_one()
        assert conn.last_success_at is not None and conn.status == "connected"

    async with session_factory() as session:
        await set_org_context(session, org_b.id)
        assert (
            list((await session.execute(select(Evidence).where(Evidence.run_id == run_b.id))).all())
            == []
        )


@pytest.mark.asyncio
async def test_rejected_credentials_mark_connection_without_leaking(
    connection_env: None,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    settings = get_settings()
    connections = DataConnectionService(settings=settings)
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await connections.connect(
            session,
            org_id=org_a.id,
            actor_user_id=None,
            vendor="mock_vendor",
            credentials={"api_key": SECRET},
        )
        await session.commit()
        resolved = await connections.resolve_credentials(session, org_a.id, ["mock_vendor"])
        assert resolved == {"mock_vendor": {"api_key": SECRET}}

    # The vendor revokes the key: the stored credential no longer authenticates.
    orch = ResilientIngestionOrchestrator(settings=settings, sources={})
    orch.register(MockVendorSource())
    ticker = f"RJ{uuid4().hex[:5]}".upper()
    result = await orch.fetch_ticker(
        ticker,
        ["mock_vendor"],
        org_id=org_a.id,
        credentials={"mock_vendor": {"api_key": "revoked"}},
    )
    outcome = result.by_source["mock_vendor"]
    assert outcome.error == "vendor_auth_failed"
    assert "revoked" not in repr(outcome)

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await connections.record_sync(session, org_a.id, {"mock_vendor": outcome.error})
        await session.commit()
        view = (await connections.list_connections(session, org_a.id))[0]
    assert view.status == "auth_failed" and view.last_error == "vendor_auth_failed"
    assert not hasattr(view, "encrypted_credential")


@pytest.mark.asyncio
async def test_rewrap_stale_after_key_rotation(
    monkeypatch: pytest.MonkeyPatch,
    connection_env: None,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    import os

    old_key = os.environ["DATA_CONNECTION_KEY"]
    get_settings.cache_clear()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        await DataConnectionService().connect(
            session,
            org_id=org_a.id,
            actor_user_id=None,
            vendor="mock_vendor",
            credentials={"api_key": SECRET},
        )
        await session.commit()

    new_key = generate_master_key()
    monkeypatch.setenv("DATA_CONNECTION_KEY", new_key)
    monkeypatch.setenv("DATA_CONNECTION_KEY_VERSION", "2")
    monkeypatch.setenv("DATA_CONNECTION_PREVIOUS_KEYS", f"1:{old_key}")
    get_settings.cache_clear()
    service = DataConnectionService()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        assert await service.rewrap_stale(session, org_a.id) == 1
        await session.commit()

    # Old key dropped entirely: the rotated row still decrypts.
    monkeypatch.delenv("DATA_CONNECTION_PREVIOUS_KEYS")
    get_settings.cache_clear()
    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        resolved = await DataConnectionService().resolve_credentials(
            session, org_a.id, ["mock_vendor"]
        )
        assert resolved["mock_vendor"]["api_key"] == SECRET
        assert (await DataConnectionService().list_connections(session, org_a.id))[
            0
        ].key_version == 2
