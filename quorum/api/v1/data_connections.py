"""Bring-your-own-credentials data connections. Admin only; secrets are write-only."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from quorum.api.deps import DbSession, SettingsDep, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.data_connection_service import (
    ConnectionView,
    DataConnectionService,
    VendorInfo,
)

router = APIRouter(prefix="/data-connections", tags=["data-connections"])

Admin = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]


class ConnectRequest(BaseModel):
    # Write-only: accepted here, never present in any response model.
    credentials: dict[str, str] = Field(min_length=1, max_length=10, repr=False)


class VendorFieldResponse(BaseModel):
    name: str
    label: str
    secret: bool


class VendorResponse(BaseModel):
    vendor: str
    display_name: str
    description: str
    available: bool
    demo: bool
    fields: list[VendorFieldResponse]


class ConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    vendor: str
    display_name: str
    status: str
    # Masked per-field hints (e.g. "••••abcd"); never the credential.
    hints: dict[str, str]
    key_version: int
    last_success_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class TestResponse(BaseModel):
    __test__ = False

    ok: bool
    status: str
    error: str | None = None


def get_data_connection_service(settings: SettingsDep) -> DataConnectionService:
    return DataConnectionService(settings=settings)


ServiceDep = Annotated[DataConnectionService, Depends(get_data_connection_service)]


def _vendor(info: VendorInfo) -> VendorResponse:
    return VendorResponse(
        vendor=info.vendor,
        display_name=info.display_name,
        description=info.description,
        available=info.available,
        demo=info.demo,
        fields=[VendorFieldResponse(**vars(f)) for f in info.fields],
    )


def _connection(view: ConnectionView) -> ConnectionResponse:
    return ConnectionResponse.model_validate(view)


@router.get("/vendors", response_model=list[VendorResponse])
async def list_vendors(_org: Admin, service: ServiceDep) -> list[VendorResponse]:
    return [_vendor(info) for info in service.catalog()]


@router.get("", response_model=list[ConnectionResponse])
async def list_connections(
    org: Admin, db: DbSession, service: ServiceDep
) -> list[ConnectionResponse]:
    return [_connection(v) for v in await service.list_connections(db, org.org_id)]


@router.put("/{vendor}", response_model=ConnectionResponse)
async def connect_vendor(
    vendor: str, body: ConnectRequest, org: Admin, db: DbSession, service: ServiceDep
) -> ConnectionResponse:
    view = await service.connect(
        db,
        org_id=org.org_id,
        actor_user_id=org.user_id,
        vendor=vendor,
        credentials=body.credentials,
    )
    return _connection(view)


@router.post("/{vendor}/test", response_model=TestResponse)
async def test_vendor(vendor: str, org: Admin, db: DbSession, service: ServiceDep) -> TestResponse:
    result = await service.test(db, org_id=org.org_id, actor_user_id=org.user_id, vendor=vendor)
    return TestResponse(ok=result.ok, status=result.status, error=result.error)


@router.delete("/{vendor}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_vendor(vendor: str, org: Admin, db: DbSession, service: ServiceDep) -> None:
    await service.disconnect(db, org_id=org.org_id, actor_user_id=org.user_id, vendor=vendor)
