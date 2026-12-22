import base64
import json
import logging
import re
from dataclasses import dataclass
from uuid import UUID

import jwt
from jwt import PyJWKClient
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings
from quorum.domain.auth import AuthContext
from quorum.domain.enums import Role
from quorum.domain.errors import (
    AuthenticationError,
    ConfigurationError,
    PermissionDeniedError,
    QuorumError,
    ServiceUnavailableError,
)
from quorum.domain.models import Organization, User
from quorum.infra.clerk_client import ClerkClient, get_clerk_client
from quorum.infra.db import set_org_context
from quorum.repositories.membership import MembershipRepository
from quorum.repositories.organization import OrganizationRepository
from quorum.repositories.user import UserRepository
from quorum.services.api_key_service import ApiKeyService, is_api_key_token

logger = logging.getLogger(__name__)

# Synthetic address used when neither the token nor the Clerk API yields a real
# email. `.clerk` is not a routable TLD — anything sent here hard-bounces, so
# callers must check `is_placeholder_email` before attempting delivery.
PLACEHOLDER_EMAIL_DOMAIN = "users.clerk"

# Clerk JWT templates name the email claim inconsistently across versions.
_EMAIL_CLAIM_KEYS = (
    "email",
    "email_address",
    "primary_email_address",
    "primary_email",
)


def placeholder_email_for(clerk_sub: str) -> str:
    return f"{clerk_sub}@{PLACEHOLDER_EMAIL_DOMAIN}"


def is_placeholder_email(email: str | None) -> bool:
    return bool(email) and email.strip().lower().endswith(f"@{PLACEHOLDER_EMAIL_DOMAIN}")


_CLERK_ROLE_MAP: dict[str, Role] = {
    "admin": Role.ADMIN,
    "org:admin": Role.ADMIN,
    "manager": Role.MANAGER,
    "org:manager": Role.MANAGER,
    "analyst": Role.ANALYST,
    "org:analyst": Role.ANALYST,
    "member": Role.VIEWER,
    "basic_member": Role.VIEWER,
    "org:member": Role.VIEWER,
    "viewer": Role.VIEWER,
    "org:viewer": Role.VIEWER,
}


@dataclass(frozen=True, slots=True)
class ClerkOrgClaims:
    clerk_org_id: str
    role: str | None
    slug: str | None
    name: str | None


class AuthService:
    def __init__(
        self,
        user_repo: UserRepository | None = None,
        api_key_service: ApiKeyService | None = None,
        membership_repo: MembershipRepository | None = None,
        org_repo: OrganizationRepository | None = None,
        clerk_client: ClerkClient | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._api_key_service = api_key_service or ApiKeyService()
        self._membership_repo = membership_repo or MembershipRepository()
        self._org_repo = org_repo or OrganizationRepository()
        self._clerk_client = clerk_client or get_clerk_client()
        self._jwks_client: PyJWKClient | None = None

    async def authenticate_bearer(
        self,
        session: AsyncSession,
        settings: Settings,
        token: str,
    ) -> AuthContext:
        # Org API keys are not Clerk JWTs; they carry their own scopes.
        if is_api_key_token(token):
            return await self._api_key_service.authenticate(session, token)

        if settings.dev_auth_bypass:
            return await self._authenticate_dev_bypass(session, token)

        if settings.clerk_configured:
            claims = self._verify_clerk_jwt(settings, token)
            return await self._context_from_clerk_claims(session, claims)

        raise AuthenticationError("Authentication is not configured")

    async def get_organization(self, session: AsyncSession, org_id: UUID) -> Organization | None:
        return await self._org_repo.get_by_id(session, org_id)

    async def sync_clerk_org(
        self,
        session: AsyncSession,
        settings: Settings,
        token: str,
        *,
        org_name: str | None = None,
        org_slug: str | None = None,
    ) -> AuthContext:
        if not settings.clerk_configured:
            raise ServiceUnavailableError("Clerk authentication is not configured")

        claims = self._verify_clerk_jwt(settings, token)
        org_claims = self._extract_org_claims(claims)
        if not org_claims.clerk_org_id:
            raise PermissionDeniedError("Select an active Clerk organization before syncing")

        # Clerk is the source of truth for the org's display name (QA D12): pass only a
        # real name, so an existing org can be renamed but never to the placeholder.
        real_name = (org_name or org_claims.name or "").strip() or None
        org = await self._get_or_create_clerk_org(
            session,
            org_claims,
            name=real_name,
            slug=org_slug,
        )

        role = self._map_clerk_role(org_claims.role) or Role.ADMIN
        return await self._ensure_user_membership(
            session,
            claims=claims,
            org=org,
            default_role=role,
            sync_role_from_token=True,
        )

    async def _authenticate_dev_bypass(self, session: AsyncSession, token: str) -> AuthContext:
        try:
            payload = json.loads(base64.urlsafe_b64decode(self._pad_b64(token)).decode())
            user_id = UUID(str(payload["sub"]))
            org_id = UUID(str(payload["org_id"]))
            role = str(payload["role"])
            email = str(payload["email"])
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise AuthenticationError("Invalid dev auth token") from exc

        await set_org_context(session, org_id)

        clerk_id = str(user_id)
        user = await self._user_repo.get_by_clerk_id(session, clerk_id)
        if user is None:
            user = await self._user_repo.create(
                session,
                clerk_id=clerk_id,
                email=email,
                full_name=email.split("@")[0],
            )

        membership = await self._membership_repo.get_for_user_org(
            session, user_id=user.id, org_id=org_id
        )
        if membership is None:
            await self._membership_repo.create(
                session,
                org_id=org_id,
                user_id=user.id,
                role=Role(role),
            )
        elif membership.role != role:
            membership.role = Role(role)

        return AuthContext(user_id=user.id, org_id=org_id, role=role, email=user.email)

    def _verify_clerk_jwt(self, settings: Settings, token: str) -> dict:
        try:
            if settings.clerk_jwt_key:
                return jwt.decode(
                    token,
                    settings.clerk_jwt_key,
                    algorithms=["HS256"],
                    issuer=settings.clerk_jwt_issuer,
                    options={"verify_aud": False},
                )

            jwks_url = settings.clerk_jwks_url
            if not jwks_url and settings.clerk_jwt_issuer:
                jwks_url = settings.clerk_jwt_issuer.rstrip("/") + "/.well-known/jwks.json"

            if not jwks_url:
                raise ConfigurationError("Clerk JWKS URL is not configured")

            if self._jwks_client is None or self._jwks_client.uri != jwks_url:
                self._jwks_client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)

            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=settings.clerk_jwt_issuer,
                options={"verify_aud": False},
            )
        except QuorumError:
            raise
        except Exception as exc:
            raise AuthenticationError("Invalid or expired token") from exc

    async def _context_from_clerk_claims(self, session: AsyncSession, claims: dict) -> AuthContext:
        org_claims = self._extract_org_claims(claims)
        if not org_claims.clerk_org_id:
            raise PermissionDeniedError("Active organization required — select an org in Clerk")

        org = await self._get_or_create_clerk_org(session, org_claims)

        default_role = self._map_clerk_role(org_claims.role) or Role.VIEWER
        return await self._ensure_user_membership(
            session,
            claims=claims,
            org=org,
            default_role=default_role,
            sync_role_from_token=bool(org_claims.role),
        )

    async def _get_or_create_clerk_org(
        self,
        session: AsyncSession,
        org_claims: ClerkOrgClaims,
        *,
        name: str | None = None,
        slug: str | None = None,
    ) -> Organization:
        org = await self._org_repo.get_by_clerk_org_id(session, org_claims.clerk_org_id)
        if org is not None:
            # Whichever call provisioned the org first may have stored the placeholder
            # "Organization <id>"; follow the Clerk name once one is known (QA D12).
            real_name = (name or org_claims.name or "").strip()
            if real_name and real_name != org.name:
                await set_org_context(session, org.id)
                await self._org_repo.rename(session, org, real_name)
            return org

        resolved_name = name or org_claims.name or f"Organization {org_claims.clerk_org_id[-8:]}"
        resolved_slug = (
            slug or org_claims.slug or self._slugify(resolved_name, org_claims.clerk_org_id)
        )
        existing_slug = await self._org_repo.get_by_slug(session, resolved_slug)
        if existing_slug is not None:
            resolved_slug = f"{resolved_slug}-{org_claims.clerk_org_id[-8:].lower()}"

        return await self._org_repo.create(
            session,
            name=resolved_name,
            slug=resolved_slug[:100],
            settings={"clerk_org_id": org_claims.clerk_org_id},
        )

    async def _ensure_user_membership(
        self,
        session: AsyncSession,
        *,
        claims: dict,
        org: Organization,
        default_role: Role,
        sync_role_from_token: bool,
    ) -> AuthContext:
        clerk_sub = str(claims.get("sub", ""))
        if not clerk_sub:
            raise AuthenticationError("Token missing subject claim")

        email = self._extract_email(claims)
        await set_org_context(session, org.id)

        user = await self._user_repo.get_by_clerk_id(session, clerk_sub)
        if user is None:
            email = email or await self._clerk_client.get_primary_email(clerk_sub) or ""
            user = await self._user_repo.create(
                session,
                clerk_id=clerk_sub,
                email=email or placeholder_email_for(clerk_sub),
                full_name=email.split("@")[0] if email else clerk_sub,
            )
        elif is_placeholder_email(user.email):
            # The row predates a working email claim (or Clerk was unreachable
            # then). Heal it now so report delivery stops bouncing.
            resolved = email or await self._clerk_client.get_primary_email(clerk_sub)
            if resolved:
                await self._backfill_email(session, user, resolved, clerk_sub)

        membership = await self._membership_repo.get_for_user_org(
            session, user_id=user.id, org_id=org.id
        )
        if membership is None:
            await self._membership_repo.create(
                session,
                org_id=org.id,
                user_id=user.id,
                role=default_role,
            )
            role_str = str(default_role)
        elif sync_role_from_token and str(membership.role) != str(default_role):
            membership.role = default_role
            role_str = str(default_role)
        else:
            role_str = str(membership.role)

        return AuthContext(
            user_id=user.id,
            org_id=org.id,
            role=role_str,
            email=user.email,
        )

    async def _backfill_email(
        self,
        session: AsyncSession,
        user: User,
        resolved: str,
        clerk_sub: str,
    ) -> None:
        # users.email is UNIQUE — a duplicate row holding this address would
        # otherwise raise here and break every request for this user.
        existing = await self._user_repo.get_by_email(session, resolved)
        if existing is not None and existing.id != user.id:
            logger.warning(
                "skipped email backfill: address already belongs to another user",
                extra={"clerk_user_id": clerk_sub, "user_id": str(user.id)},
            )
            return
        user.email = resolved
        if not user.full_name or user.full_name == clerk_sub:
            user.full_name = resolved.split("@")[0]

    @staticmethod
    def _extract_email(claims: dict) -> str:
        for key in _EMAIL_CLAIM_KEYS:
            value = claims.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        user_claim = claims.get("user")
        if isinstance(user_claim, dict):
            return AuthService._extract_email(user_claim)
        return ""

    @staticmethod
    def _extract_org_claims(claims: dict) -> ClerkOrgClaims:
        org_id_raw = claims.get("org_id") or claims.get("orgId")
        role = claims.get("org_role") or claims.get("role")
        slug: str | None = None
        name: str | None = None

        org_claim = claims.get("o")
        if isinstance(org_claim, dict):
            org_id_raw = org_id_raw or org_claim.get("id")
            role = role or org_claim.get("rol") or org_claim.get("role")
            slug_val = org_claim.get("slg") or org_claim.get("slug")
            name_val = org_claim.get("name")
            if slug_val:
                slug = str(slug_val)
            if name_val:
                name = str(name_val)

        org_membership = claims.get("org_membership")
        if isinstance(org_membership, dict):
            org_data = org_membership.get("organization")
            if isinstance(org_data, dict):
                org_id_raw = org_id_raw or org_data.get("id")
            role = role or org_membership.get("role")

        clerk_org_id = str(org_id_raw).strip() if org_id_raw else None
        role_str = str(role).strip() if role else None
        return ClerkOrgClaims(
            clerk_org_id=clerk_org_id or "",
            role=role_str,
            slug=slug,
            name=name,
        )

    @staticmethod
    def _map_clerk_role(role: str | None) -> Role | None:
        if not role:
            return None
        normalized = role.strip().lower()
        if normalized in _CLERK_ROLE_MAP:
            return _CLERK_ROLE_MAP[normalized]
        if normalized.startswith("org:"):
            suffix = normalized.removeprefix("org:")
            return _CLERK_ROLE_MAP.get(suffix) or _CLERK_ROLE_MAP.get(f"org:{suffix}")
        return None

    @staticmethod
    def _slugify(name: str, clerk_org_id: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if slug:
            return slug[:100]
        return clerk_org_id.replace("_", "-")[:100]

    @staticmethod
    def _pad_b64(value: str) -> bytes:
        padding = "=" * (-len(value) % 4)
        return (value + padding).encode()
