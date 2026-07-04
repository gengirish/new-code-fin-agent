import pytest
from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert "db" in body
    assert "redis" in body


@pytest.mark.integration
def test_health_pings_db_when_database_url_set(
    client: TestClient,
    require_postgres: str,
) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["db"] == "up"
