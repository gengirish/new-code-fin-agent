"""HTTP observability middleware tests."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from quorum.api.middleware import REQUEST_ID_HEADER


@pytest.mark.integration
@pytest.mark.asyncio
async def test_health_response_includes_request_id(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/health")

    assert response.status_code == 200
    assert REQUEST_ID_HEADER in response.headers
    assert len(response.headers[REQUEST_ID_HEADER]) >= 8


@pytest.mark.integration
@pytest.mark.asyncio
async def test_request_id_echoed_from_client(async_client: AsyncClient) -> None:
    custom_id = "client-correlation-id-abc"
    response = await async_client.get(
        "/api/v1/health",
        headers={REQUEST_ID_HEADER: custom_id},
    )

    assert response.status_code == 200
    assert response.headers[REQUEST_ID_HEADER] == custom_id
