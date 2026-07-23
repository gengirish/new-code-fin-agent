import pytest
from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert "db" in body
    assert "redis" in body
    assert body["mode"] in {"live", "stub"}
    assert body["llm"] in {"live", "stub"}
    assert body["ingestion"] in {"live", "stub"}
    # mode is "live" only when both LLM and ingestion are live.
    assert (body["mode"] == "live") == (body["llm"] == "live" and body["ingestion"] == "live")


def test_health_mode_stub_when_llm_stub_enabled(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUORUM_LLM_STUB", "1")
    body = client.get("/api/v1/health").json()
    assert body["llm"] == "stub"
    assert body["mode"] == "stub"


@pytest.mark.integration
def test_health_pings_db_when_database_url_set(
    client: TestClient,
    require_postgres: str,
) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["db"] == "up"
