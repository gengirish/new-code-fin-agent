"""Billing API and service tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from quorum.config import Settings
from quorum.domain.enums import Role
from quorum.domain.models import Organization, User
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
