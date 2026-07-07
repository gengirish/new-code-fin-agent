"""Internal cron endpoints and ops config."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from quorum.config import Settings, get_settings


@pytest.mark.unit
def test_settings_loads_cron_and_alert_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.com/alerts")
    get_settings.cache_clear()

    settings = Settings()

    assert settings.cron_secret == "test-cron-secret"
    assert settings.alert_webhook_url == "https://hooks.example.com/alerts"


@pytest.mark.unit
def test_measure_outcomes_cron_rejects_without_secret(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    get_settings.cache_clear()

    response = client.post("/api/v1/internal/cron/measure-outcomes")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or missing cron secret"


@pytest.mark.unit
def test_watchlist_autopilot_cron_rejects_without_secret(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    get_settings.cache_clear()

    response = client.post("/api/v1/internal/cron/watchlist-autopilot")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or missing cron secret"
