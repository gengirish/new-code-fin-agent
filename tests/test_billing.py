"""Billing API and service tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from quorum.config import Settings, get_settings
from quorum.domain.enums import Role
from quorum.domain.models import Organization, User
from quorum.infra.db import set_org_context
from quorum.repositories.subscription import SubscriptionRepository
from quorum.services.billing_service import STUB_CHECKOUT_URL, BillingService

from tests.conftest import dev_auth_header


@pytest.mark.asyncio
async def test_create_checkout_session_stub_when_no_stripe() -> None:
    settings = Settings(stripe_secret_key=None)
    service = BillingService(settings=settings)

    result = await service.create_checkout_session(uuid4(), plan="pro")

    assert result["stub"] is True
    assert result["url"] == STUB_CHECKOUT_URL
    assert "stub" in str(result["label"]).lower()
    assert "stub" in str(result["url"]).lower()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_checkout_endpoint_returns_labeled_stub_url(
    async_client: AsyncClient,
    org_a: Organization,
) -> None:
    headers = dev_auth_header(org_a.id, Role.ADMIN, f"billing-{uuid4().hex[:8]}@test.quorum")

    response = await async_client.post(
        "/api/v1/billing/checkout",
        json={"plan": "pro"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["stub"] is True
    assert "stub" in body["url"].lower()
    assert body.get("label") == "stub-not-configured"
    assert "X-Quorum-Disclaimer" in response.headers
    assert "not investment advice" in response.headers["X-Quorum-Disclaimer"].lower()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_usage_empty_org(
    async_client: AsyncClient,
    org_a: Organization,
    user_a: User,
    user_a_clerk_sub,
    membership_a,
) -> None:
    headers = dev_auth_header(
        org_a.id,
        Role.ADMIN,
        user_a.email,
        user_id=user_a_clerk_sub,
    )

    response = await async_client.get("/api/v1/billing/usage", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total_analysis_runs"] == 0
    assert body["records"] == []
    assert body["subscription"] is None
    assert body["stub"] is True


@pytest.mark.asyncio
async def test_handle_webhook_stub_when_no_stripe() -> None:
    settings = Settings(stripe_secret_key=None)
    service = BillingService(settings=settings)

    result = await service.handle_webhook(None, b"{}", "sig_test")  # type: ignore[arg-type]

    assert result["stub"] is True
    assert result["received"] is True


@pytest.mark.integration
def test_webhook_endpoint_stub_when_no_stripe(
    client: TestClient,
    migrated_db: str,
) -> None:
    response = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig_test"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["stub"] is True
    assert body["received"] is True


# --- signed webhooks, verified for real (construct_event is not mocked) -----------------
_WEBHOOK_SECRET = "whsec_test_checkout"


def _signed(event: dict, secret: str = _WEBHOOK_SECRET) -> tuple[bytes, dict[str, str]]:
    """Body and headers exactly as Stripe signs them: HMAC-SHA256 over ``"{t}.{body}"``."""
    body = json.dumps(event).encode()
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return body, {"stripe-signature": f"t={ts},v1={sig}", "content-type": "application/json"}


def _checkout_completed(*, metadata: dict, client_reference_id: str | None = None) -> dict:
    return {
        "id": f"evt_{uuid4().hex[:12]}",
        "object": "event",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": f"cs_{uuid4().hex[:12]}",
                "object": "checkout.session",
                "customer": "cus_test_123",
                "subscription": "sub_test_456",
                "client_reference_id": client_reference_id,
                "metadata": metadata,
            }
        },
    }


@pytest.fixture
def stripe_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    # No call reaches Stripe: the handler only verifies the signature locally.
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_not_used_for_network")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", _WEBHOOK_SECRET)
    get_settings.cache_clear()


async def _subscription(session_factory, org_id):
    async with session_factory() as session:
        await set_org_context(session, org_id)
        return await SubscriptionRepository().get_by_org(session, org_id)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_signed_checkout_completed_activates_the_subscription(
    async_client: AsyncClient,
    session_factory,
    org_a: Organization,
    stripe_configured: None,
) -> None:
    body, headers = _signed(_checkout_completed(metadata={"org_id": str(org_a.id), "plan": "pro"}))

    response = await async_client.post("/api/v1/billing/webhook", content=body, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json() == {"received": True, "type": "checkout.session.completed"}
    sub = await _subscription(session_factory, org_a.id)
    assert sub is not None
    assert (sub.plan, sub.status) == ("pro", "active")
    assert (sub.stripe_customer_id, sub.stripe_subscription_id) == ("cus_test_123", "sub_test_456")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_checkout_falls_back_to_client_reference_id_and_default_plan(
    async_client: AsyncClient,
    session_factory,
    org_a: Organization,
    stripe_configured: None,
) -> None:
    event = _checkout_completed(metadata={}, client_reference_id=str(org_a.id))
    body, headers = _signed(event)

    response = await async_client.post("/api/v1/billing/webhook", content=body, headers=headers)

    assert response.status_code == 200, response.text
    sub = await _subscription(session_factory, org_a.id)
    assert sub is not None and sub.plan == "pro"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_checkout_without_an_org_is_rejected(
    async_client: AsyncClient,
    migrated_db: str,
    stripe_configured: None,
) -> None:
    body, headers = _signed(_checkout_completed(metadata={"plan": "pro"}))

    response = await async_client.post("/api/v1/billing/webhook", content=body, headers=headers)

    assert response.status_code == 400
    assert "org_id" in response.json()["detail"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_webhook_with_a_bad_signature_is_rejected(
    async_client: AsyncClient,
    org_a: Organization,
    stripe_configured: None,
) -> None:
    event = _checkout_completed(metadata={"org_id": str(org_a.id)})
    body, headers = _signed(event, secret="whsec_someone_else")

    response = await async_client.post("/api/v1/billing/webhook", content=body, headers=headers)

    assert response.status_code == 400


@pytest.mark.integration
@pytest.mark.asyncio
async def test_other_signed_events_are_acknowledged(
    async_client: AsyncClient,
    migrated_db: str,
    stripe_configured: None,
) -> None:
    event = {"id": "evt_other", "object": "event", "type": "invoice.paid", "data": {"object": {}}}
    body, headers = _signed(event)

    response = await async_client.post("/api/v1/billing/webhook", content=body, headers=headers)

    assert response.status_code == 200
    assert response.json() == {"received": True, "type": "invoice.paid"}
