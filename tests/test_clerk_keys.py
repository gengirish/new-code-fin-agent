"""Clerk development-key detection (QA D15): warn at startup, fail in preflight."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

import pytest
from quorum.config import Settings
from quorum.infra.clerk_keys import clerk_dev_findings
from quorum.infra.production import validate_production_settings

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.unit
def test_findings_flag_test_keys_and_dev_urls_without_echoing_values() -> None:
    findings = clerk_dev_findings(
        {
            "CLERK_SECRET_KEY": "sk_test_SECRETVALUE",
            "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY": "pk_test_abc",
            "CLERK_JWKS_URL": "https://foo-bar-1.clerk.accounts.dev/.well-known/jwks.json",
        }
    )
    assert len(findings) == 3
    assert not any("SECRETVALUE" in f for f in findings)


@pytest.mark.unit
def test_findings_accept_live_keys_and_custom_domain() -> None:
    assert (
        clerk_dev_findings(
            {
                "CLERK_SECRET_KEY": "sk_live_x",
                "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY": "pk_live_y",
                "CLERK_JWKS_URL": "https://clerk.quorum.intelliforge.tech/.well-known/jwks.json",
                "CLERK_JWT_ISSUER": None,
            }
        )
        == []
    )


@pytest.mark.unit
def test_production_startup_warns_but_does_not_fail_on_test_keys(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("QUORUM_LLM_STUB", raising=False)
    monkeypatch.delenv("QUORUM_INGESTION_STUB", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    settings = Settings(
        app_env="production",
        clerk_secret_key="sk_test_abc",
        cors_origins="https://app.example.com",
    )
    with caplog.at_level(logging.WARNING, logger="quorum.infra.production"):
        validate_production_settings(settings)  # must not raise
    assert any("CLERK_SECRET_KEY is a Clerk development key" in r.message for r in caplog.records)
    assert not any("sk_test_abc" in r.message for r in caplog.records)


@pytest.mark.unit
def test_preflight_script_exits_nonzero_on_test_keys(tmp_path: Path) -> None:
    bad = tmp_path / "bad.env"
    bad.write_text("# comment\nexport CLERK_SECRET_KEY='sk_test_abc'\n")
    good = tmp_path / "good.env"
    good.write_text('NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY="pk_live_abc"\n')
    script = str(ROOT / "scripts" / "preflight_clerk_keys.py")

    fail = subprocess.run([sys.executable, script, str(bad)], capture_output=True, text=True)
    assert fail.returncode == 1
    assert "CLERK_SECRET_KEY" in fail.stdout and "sk_test_abc" not in fail.stdout

    ok = subprocess.run([sys.executable, script, str(good)], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout
