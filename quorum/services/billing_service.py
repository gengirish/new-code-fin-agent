"""Stripe billing — checkout sessions, webhooks, and usage metering."""

from __future__ import annotations

import json
from uuid import UUID

import stripe
from sqlalchemy.ext.asyncio import AsyncSession

from quorum.config import Settings, get_settings
from quorum.infra.db import set_org_context
from quorum.repositories.subscription import SubscriptionRepository
from quorum.repositories.usage import UsageRepository

STUB_CHECKOUT_URL = "https://stub.quorum.local/billing/checkout?label=stub-not-configured"

DEFAULT_SUCCESS_URL = "http://localhost:3000/settings?billing=success"
DEFAULT_CANCEL_URL = "http://localhost:3000/settings?billing=cancel"


class BillingService:
    def __init__(
        self,
        *,
        usage_repo: UsageRepository | None = None,
        subscription_repo: SubscriptionRepository | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._usage_repo = usage_repo or UsageRepository()
        self._subscription_repo = subscription_repo or SubscriptionRepository()
        self._settings = settings or get_settings()

    def _price_id_for_plan(self, plan: str) -> str:
        mapping = {
            "pro": self._settings.stripe_price_id_pro,
            "team": self._settings.stripe_price_id_team,
        }
        price_id = mapping.get(plan.lower())
        if not price_id:
            raise ValueError(f"No Stripe price configured for plan: {plan}")
        return price_id

    async def create_checkout_session(
        self,
        org_id: UUID,
        *,
        plan: str = "pro",
        success_url: str | None = None,
        cancel_url: str | None = None,
    ) -> dict[str, object]:
        if not self._settings.stripe_secret_key:
            return {
                "url": STUB_CHECKOUT_URL,
                "stub": True,
                "label": "stub-not-configured",
                "message": "Stripe not configured — returning labeled stub checkout URL",
                "plan": plan,
                "org_id": str(org_id),
            }

        price_id = self._price_id_for_plan(plan)
        stripe.api_key = self._settings.stripe_secret_key
        session = stripe.checkout.Session.create(
            mode="subscription",
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=success_url or DEFAULT_SUCCESS_URL,
            cancel_url=cancel_url or DEFAULT_CANCEL_URL,
            metadata={"org_id": str(org_id), "plan": plan},
            client_reference_id=str(org_id),
        )
        return {
            "url": session.url or "",
            "stub": False,
            "session_id": session.id,
            "plan": plan,
            "org_id": str(org_id),
        }

    async def handle_webhook(
        self,
        session: AsyncSession,
        payload: bytes,
        sig_header: str,
    ) -> dict[str, object]:
        if not self._settings.stripe_secret_key:
            return {
                "stub": True,
                "received": True,
                "message": "Stripe not configured — webhook acknowledged in stub mode",
            }

        if not self._settings.stripe_webhook_secret:
            raise ValueError("STRIPE_WEBHOOK_SECRET is required for webhook verification")

        stripe.api_key = self._settings.stripe_secret_key
        try:
            stripe.Webhook.construct_event(
                payload,
                sig_header,
                self._settings.stripe_webhook_secret,
            )
        except stripe.SignatureVerificationError as exc:
            raise ValueError("Invalid Stripe signature") from exc

        # Read the verified payload as plain JSON. The StripeObject construct_event
        # returns stopped being a dict in stripe-python 12, so ``.get`` on it raises
        # AttributeError and every checkout event failed with a 500.
        event = json.loads(payload)
        event_type = event["type"]
        if event_type == "checkout.session.completed":
            checkout_session = event["data"]["object"]
            metadata = checkout_session.get("metadata") or {}
            org_id_str = metadata.get("org_id") or checkout_session.get("client_reference_id")
            if not org_id_str:
                raise ValueError("checkout.session.completed missing org_id metadata")

            org_id = UUID(str(org_id_str))
            plan = str(metadata.get("plan", "pro"))
            await set_org_context(session, org_id)
            await self._subscription_repo.upsert(
                session,
                org_id=org_id,
                plan=plan,
                status="active",
                stripe_customer_id=checkout_session.get("customer"),
                stripe_subscription_id=checkout_session.get("subscription"),
            )

        return {"received": True, "type": event_type}

    async def record_usage(
        self,
        session: AsyncSession,
        org_id: UUID,
        metric: str,
        quantity: int = 1,
    ) -> None:
        await set_org_context(session, org_id)
        await self._usage_repo.create(
            session,
            org_id=org_id,
            metric=metric,
            quantity=quantity,
        )

    async def get_usage_summary(
        self,
        session: AsyncSession,
        org_id: UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, object]:
        await set_org_context(session, org_id)
        records = await self._usage_repo.list_by_org(
            session,
            org_id,
            limit=limit,
            offset=offset,
        )
        analysis_runs = await self._usage_repo.sum_by_metric(
            session,
            org_id,
            "analysis_run",
        )
        subscription = await self._subscription_repo.get_by_org(session, org_id)
        return {
            "total_analysis_runs": analysis_runs,
            "records": records,
            "subscription": subscription,
            "stub": not self._settings.stripe_secret_key,
        }
