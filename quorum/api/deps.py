from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.domain.auth import AuthContext, OrgContext
from quorum.infra.db import get_session_factory, set_org_context
from quorum.services.auth_service import AuthService

_bearer = HTTPBearer(auto_error=False)


def get_settings_dep() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


async def get_db(settings: SettingsDep) -> AsyncIterator[AsyncSession]:
    factory = get_session_factory(settings)
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_auth_service() -> AuthService:
    return AuthService()


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_auth(
    settings: SettingsDep,
    db: DbSession,
    auth_service: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    return await auth_service.authenticate_bearer(db, settings, credentials.credentials)


CurrentAuth = Annotated[AuthContext, Depends(get_current_auth)]


async def _org_context(auth: AuthContext, db: AsyncSession) -> OrgContext:
    await set_org_context(db, auth.org_id)
    return OrgContext(
        org_id=auth.org_id,
        user_id=auth.user_id,
        role=auth.role,
        scopes=auth.scopes,
        api_key_id=auth.api_key_id,
    )


async def get_current_org(auth: CurrentAuth, db: DbSession) -> OrgContext:
    # Default-deny for API keys: an endpoint is reachable by a key only if it declares
    # the scope it needs with ``require_scope``. Everything guarded by ``CurrentOrg`` or
    # ``require_role`` alone (billing, members, key management...) stays Clerk-only.
    if auth.api_key_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API keys cannot access this endpoint",
        )
    return await _org_context(auth, db)


CurrentOrg = Annotated[OrgContext, Depends(get_current_org)]


def require_role(*roles: str) -> Callable[..., OrgContext]:
    allowed = set(roles)

    async def _require_role(org: CurrentOrg) -> OrgContext:
        if org.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return org

    return _require_role


def require_scope(scope: str, *, roles: tuple[str, ...] | None = None) -> Callable[..., OrgContext]:
    """Allow Clerk users (optionally limited to ``roles``) and API keys holding ``scope``.

    Scopes restrict API keys only; Clerk users are governed by roles, as before.
    """

    async def _require_scope(auth: CurrentAuth, db: DbSession) -> OrgContext:
        if auth.scopes is not None and scope not in auth.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key is missing required scope: {scope}",
            )
        if roles is not None and auth.role not in set(roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return await _org_context(auth, db)

    return _require_scope
