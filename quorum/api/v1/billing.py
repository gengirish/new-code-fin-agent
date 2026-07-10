from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from quorum.api.deps import DbSession, require_role
from quorum.domain.auth import OrgContext
from quorum.domain.enums import Role
from quorum.services.billing_service import BillingService

router = APIRouter(prefix="/billing", tags=["billing"])

AdminOnly = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]


class CheckoutRequest(BaseModel):
    plan: str = Field(default="pro", min_length=1, max_length=50)
    success_url: str | None = Field(default=None, max_length=2048)
    cancel_url: str | None = Field(default=None, max_length=2048)


class CheckoutResponse(BaseModel):
    url: str
    stub: bool = False
    label: str | None = None
    message: str | None = None
    plan: str | None = None


class UsageRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    metric: str
    quantity: int
    recorded_at: datetime


class SubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    plan: str
    status: str
    current_period_end: datetime | None


class UsageSummaryResponse(BaseModel):
    total_analysis_runs: int
    records: list[UsageRecordResponse]
    subscription: SubscriptionResponse | None
    stub: bool = False


def _get_billing_service() -> BillingService:
    return BillingService()


@router.get("/usage", response_model=UsageSummaryResponse)
async def get_usage(
    org: AdminOnly,
    db: DbSession,
    service: Annotated[BillingService, Depends(_get_billing_service)],
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> UsageSummaryResponse:
    summary = await service.get_usage_summary(
        db,
        org.org_id,
        limit=limit,
        offset=offset,
    )
    subscription = summary.get("subscription")
    return UsageSummaryResponse(
        total_analysis_runs=int(summary["total_analysis_runs"]),
        records=[
            UsageRecordResponse.model_validate(record)
            for record in summary["records"]  # type: ignore[union-attr]
        ],
        subscription=SubscriptionResponse.model_validate(subscription)
        if subscription is not None
        else None,
        stub=bool(summary.get("stub", False)),
    )


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(
    body: CheckoutRequest,
    org: AdminOnly,
    service: Annotated[BillingService, Depends(_get_billing_service)],
) -> CheckoutResponse:
    try:
        result = await service.create_checkout_session(
            org.org_id,
            plan=body.plan,
            success_url=body.success_url,
            cancel_url=body.cancel_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return CheckoutResponse(
        url=str(result["url"]),
        stub=bool(result.get("stub", False)),
        label=str(result["label"]) if result.get("label") else None,
        message=str(result["message"]) if result.get("message") else None,
        plan=str(result["plan"]) if result.get("plan") else body.plan,
    )


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    db: DbSession,
    service: Annotated[BillingService, Depends(_get_billing_service)],
) -> dict[str, object]:
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    try:
        return await service.handle_webhook(db, payload, sig_header)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
