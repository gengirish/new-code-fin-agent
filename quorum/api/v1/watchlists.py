from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from quorum.api.deps import CurrentOrg, DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.watchlist_service import WatchlistService

router = APIRouter(prefix="/watchlists", tags=["watchlists"])

AnalystOrAbove = Annotated[
    OrgContext,
    Depends(require_role(Role.ANALYST, Role.MANAGER, Role.ADMIN)),
]


class CreateWatchlistRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class WatchlistResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_by: UUID | None
    created_at: datetime


class WatchlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    watchlist_id: UUID
    ticker_symbol: str
    added_at: datetime


class AddTickerRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=32)


def _get_watchlist_service() -> WatchlistService:
    return WatchlistService()


@router.post("", response_model=WatchlistResponse, status_code=status.HTTP_201_CREATED)
async def create_watchlist(
    body: CreateWatchlistRequest,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> WatchlistResponse:
    row = await service.create_watchlist(
        db,
        org.org_id,
        body.name,
        created_by=org.user_id,
    )
    return WatchlistResponse.model_validate(row)


@router.get("", response_model=list[WatchlistResponse])
async def list_watchlists(
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> list[WatchlistResponse]:
    rows = await service.list_watchlists(db, org.org_id)
    return [WatchlistResponse.model_validate(row) for row in rows]


@router.get("/{watchlist_id}", response_model=WatchlistResponse)
async def get_watchlist(
    watchlist_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> WatchlistResponse:
    row = await service.get_watchlist(db, org.org_id, watchlist_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Watchlist not found")
    return WatchlistResponse.model_validate(row)


@router.delete("/{watchlist_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_watchlist(
    watchlist_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> None:
    deleted = await service.delete_watchlist(db, org.org_id, watchlist_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Watchlist not found")


@router.get("/{watchlist_id}/items", response_model=list[WatchlistItemResponse])
async def list_watchlist_items(
    watchlist_id: UUID,
    org: CurrentOrg,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> list[WatchlistItemResponse]:
    watchlist = await service.get_watchlist(db, org.org_id, watchlist_id)
    if watchlist is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Watchlist not found")
    items = await service.list_items(db, org.org_id, watchlist_id)
    return [WatchlistItemResponse.model_validate(item) for item in items]


@router.post(
    "/{watchlist_id}/items",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_watchlist_ticker(
    watchlist_id: UUID,
    body: AddTickerRequest,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> WatchlistItemResponse:
    item = await service.add_ticker(db, org.org_id, watchlist_id, body.ticker)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Watchlist not found")
    return WatchlistItemResponse.model_validate(item)


@router.delete("/{watchlist_id}/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_watchlist_ticker(
    watchlist_id: UUID,
    item_id: UUID,
    org: AnalystOrAbove,
    db: DbSession,
    service: Annotated[WatchlistService, Depends(_get_watchlist_service)],
) -> None:
    removed = await service.remove_ticker(db, org.org_id, watchlist_id, item_id)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Watchlist item not found",
        )
