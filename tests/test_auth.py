"""Auth and RBAC endpoint tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from quorum.config import Settings
from quorum.domain.enums import Role
from quorum.domain.models import Membership, Organization, User
from quorum.infra.db import set_org_context
from quorum.repositories.user import UserRepository
from quorum.services.auth_service import AuthService, is_placeholder_email
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import dev_auth_header, make_dev_token

ME_PATH = "/api/v1/auth/me"
KEYS_PATH = "/api/v1/keys"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_me_with_dev_token_returns_200(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )
    response = await async_client.get(ME_PATH, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == str(user_a.id)
    assert body["org_id"] == str(org_a.id)
    assert body["role"] == Role.ADMIN
    assert body["email"] == user_a.email


@pytest.mark.integration
@pytest.mark.asyncio
async def test_viewer_cannot_post_api_keys(
    async_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    viewer_clerk_sub = uuid4()
    async with session_factory() as session:
        viewer = User(
            email=f"viewer-{uuid4().hex[:8]}@test.quorum",
            full_name="Viewer User",
            clerk_user_id=str(viewer_clerk_sub),
        )
        session.add(viewer)
        await session.flush()
        await set_org_context(session, org_a.id)
        session.add(Membership(org_id=org_a.id, user_id=viewer.id, role=Role.VIEWER))
        await session.commit()
        await session.refresh(viewer)

    headers = dev_auth_header(org_a.id, Role.VIEWER, viewer.email, user_id=viewer_clerk_sub)
    response = await async_client.post(KEYS_PATH, json={"name": "blocked"}, headers=headers)

    assert response.status_code == 403


@pytest.mark.integration
@pytest.mark.asyncio
async def test_admin_can_post_api_keys(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub: UUID,
    membership_a: Membership,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )
    response = await async_client.post(
        KEYS_PATH,
        json={"name": "integration-test-key", "scopes": ["read"]},
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "integration-test-key"
    assert body["key"].startswith("quorum_")
    assert body["key_prefix"]


def test_production_disables_dev_auth_bypass() -> None:
    settings = Settings(
        app_env="production",
        clerk_secret_key="sk_test_example",
        dev_auth_bypass=True,
    )
    assert settings.dev_auth_bypass is False
    assert settings.clerk_configured is True


@pytest.mark.asyncio
async def test_production_rejects_dev_bypass_token(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        app_env="production",
        clerk_secret_key="sk_test_example",
        clerk_jwt_issuer="https://clerk.example.com",
    )
    assert settings.dev_auth_bypass is False

    auth_service = AuthService()
    dev_token = make_dev_token(uuid4(), Role.ADMIN, "prod@test.quorum")

    def reject_jwt(_settings: Settings, _token: str) -> dict:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
        )

    monkeypatch.setattr(auth_service, "_verify_clerk_jwt", reject_jwt)

    with pytest.raises(HTTPException) as exc_info:
        await auth_service.authenticate_bearer(None, settings, dev_token)  # type: ignore[arg-type]

    assert exc_info.value.status_code == 401


def test_extract_org_claims_compact_clerk_session() -> None:
    claims = {
        "sub": "user_1",
        "o": {"id": "org_abc123", "rol": "admin", "slg": "acme-capital"},
    }
    org_claims = AuthService._extract_org_claims(claims)
    assert org_claims.clerk_org_id == "org_abc123"
    assert org_claims.role == "admin"
    assert org_claims.slug == "acme-capital"


@pytest.mark.parametrize(
    "claims,expected",
    [
        ({"email": "a@fund.com"}, "a@fund.com"),
        ({"email_address": "b@fund.com"}, "b@fund.com"),
        ({"primary_email_address": "c@fund.com"}, "c@fund.com"),
        ({"user": {"email": "d@fund.com"}}, "d@fund.com"),
        ({"email": "  e@fund.com  "}, "e@fund.com"),
        ({"email": ""}, ""),
        ({"sub": "user_1"}, ""),
    ],
)
def test_extract_email_handles_clerk_claim_variants(claims: dict, expected: str) -> None:
    assert AuthService._extract_email(claims) == expected


def test_is_placeholder_email() -> None:
    assert is_placeholder_email("user_3G7zX@users.clerk") is True
    assert is_placeholder_email("USER_1@Users.Clerk") is True
    assert is_placeholder_email("pm@fund.com") is False
    assert is_placeholder_email(None) is False


class _StubClerkClient:
    def __init__(self, email: str | None) -> None:
        self._email = email
        self.calls: list[str] = []

    async def get_primary_email(self, clerk_user_id: str) -> str | None:
        self.calls.append(clerk_user_id)
        return self._email


@pytest.mark.integration
@pytest.mark.asyncio
async def test_missing_email_claim_falls_back_to_clerk_api(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    clerk_sub = f"user_{uuid4().hex[:12]}"
    resolved = f"pm-{uuid4().hex[:8]}@fund.com"
    clerk = _StubClerkClient(resolved)
    service = AuthService(clerk_client=clerk)

    async with session_factory() as session:
        context = await service._ensure_user_membership(
            session,
            claims={"sub": clerk_sub},
            org=org_a,
            default_role=Role.ANALYST,
            sync_role_from_token=False,
        )
        await session.commit()

    assert context.email == resolved
    assert clerk.calls == [clerk_sub]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_placeholder_email_is_backfilled_on_next_login(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
) -> None:
    clerk_sub = f"user_{uuid4().hex[:12]}"
    local_part = f"pm-{uuid4().hex[:8]}"
    resolved = f"{local_part}@fund.com"
    stranded = AuthService(clerk_client=_StubClerkClient(None))

    async with session_factory() as session:
        context = await stranded._ensure_user_membership(
            session,
            claims={"sub": clerk_sub},
            org=org_a,
            default_role=Role.ANALYST,
            sync_role_from_token=False,
        )
        await session.commit()
    assert is_placeholder_email(context.email)

    healed = AuthService(clerk_client=_StubClerkClient(resolved))
    async with session_factory() as session:
        context = await healed._ensure_user_membership(
            session,
            claims={"sub": clerk_sub},
            org=org_a,
            default_role=Role.ANALYST,
            sync_role_from_token=False,
        )
        await session.commit()

    assert context.email == resolved

    async with session_factory() as session:
        await set_org_context(session, org_a.id)
        user = await UserRepository().get_by_clerk_id(session, clerk_sub)
        assert user is not None
        assert user.email == resolved
        assert user.full_name == local_part


@pytest.mark.integration
@pytest.mark.asyncio
async def test_backfill_skipped_when_email_belongs_to_another_user(
    session_factory: async_sessionmaker[AsyncSession],
    org_a: Organization,
    user_a: User,
) -> None:
    clerk_sub = f"user_{uuid4().hex[:12]}"
    stranded = AuthService(clerk_client=_StubClerkClient(None))
    async with session_factory() as session:
        await stranded._ensure_user_membership(
            session,
            claims={"sub": clerk_sub},
            org=org_a,
            default_role=Role.ANALYST,
            sync_role_from_token=False,
        )
        await session.commit()

    # Clerk hands back an address a different row already owns (users.email is UNIQUE).
    colliding = AuthService(clerk_client=_StubClerkClient(user_a.email))
    async with session_factory() as session:
        context = await colliding._ensure_user_membership(
            session,
            claims={"sub": clerk_sub},
            org=org_a,
            default_role=Role.ANALYST,
            sync_role_from_token=False,
        )
        await session.commit()

    assert is_placeholder_email(context.email)
