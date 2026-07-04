import base64
import json
from uuid import UUID

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings
from quorum.domain.auth import AuthContext
from quorum.domain.enums import Role
from quorum.infra.db import set_org_context
from quorum.repositories.membership import MembershipRepository
from quorum.repositories.user import UserRepository


class AuthService:
    def __init__(
        self,
        user_repo: UserRepository | None = None,
        membership_repo: MembershipRepository | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._jwks_client: PyJWKClient | None = None

    async def authenticate_bearer(
        self,
        session: AsyncSession,
        settings: Settings,
        token: str,
    ) -> AuthContext:
        if settings.dev_auth_bypass:
            return await self._authenticate_dev_bypass(session, token)

        if settings.clerk_secret_key or settings.clerk_jwt_key or settings.clerk_jwks_url:
            claims = self._verify_clerk_jwt(settings, token)
            return await self._context_from_clerk_claims(session, claims)

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is not configured",
        )

    async def _authenticate_dev_bypass(
        self, session: AsyncSession, token: str
    ) -> AuthContext:
        try:
            payload = json.loads(base64.urlsafe_b64decode(self._pad_b64(token)).decode())
            user_id = UUID(str(payload["sub"]))
            org_id = UUID(str(payload["org_id"]))
            role = str(payload["role"])
            email = str(payload["email"])
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid dev auth token",
            ) from exc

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
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Clerk JWKS URL is not configured",
                )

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
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            ) from exc

    async def _context_from_clerk_claims(
        self, session: AsyncSession, claims: dict
    ) -> AuthContext:
        clerk_sub = str(claims.get("sub", ""))
        email = str(claims.get("email") or claims.get("primary_email_address") or "")
        org_id_raw = claims.get("org_id")
        role = claims.get("org_role") or claims.get("role")

        org_claim = claims.get("o")
        if isinstance(org_claim, dict):
            org_id_raw = org_id_raw or org_claim.get("id")
            role = role or org_claim.get("rol")

        if not clerk_sub or not org_id_raw or not role:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing required org membership claims",
            )

        org_id = UUID(str(org_id_raw))
        role_str = str(role)
        await set_org_context(session, org_id)
        user = await self._user_repo.get_by_clerk_id(session, clerk_sub)
        if user is None:
            user = await self._user_repo.create(
                session,
                clerk_id=clerk_sub,
                email=email or f"{clerk_sub}@users.clerk",
                full_name=email.split("@")[0] if email else clerk_sub,
            )

        membership = await self._membership_repo.get_for_user_org(
            session, user_id=user.id, org_id=org_id
        )
        if membership is None:
            await self._membership_repo.create(
                session,
                org_id=org_id,
                user_id=user.id,
                role=Role(role_str),
            )
        elif str(membership.role) != role_str:
            membership.role = Role(role_str)

        return AuthContext(
            user_id=user.id,
            org_id=org_id,
            role=role_str,
            email=user.email,
        )

    @staticmethod
    def _pad_b64(value: str) -> bytes:
        padding = "=" * (-len(value) % 4)
        return (value + padding).encode()
