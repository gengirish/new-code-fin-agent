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


async def get_current_org(auth: CurrentAuth, db: DbSession) -> OrgContext:
    await set_org_context(db, auth.org_id)
    return OrgContext(org_id=auth.org_id, user_id=auth.user_id, role=auth.role)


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
