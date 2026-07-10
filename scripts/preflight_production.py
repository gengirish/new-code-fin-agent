#!/usr/bin/env python3
"""Pre-deploy production checklist — run before demos or releases."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

import httpx

from quorum.agents.llm_gateway import LLMGateway, stub_mode_enabled
from quorum.config import get_settings
from quorum.ingestion.base import ingestion_stub_enabled
from quorum.ingestion.yahoo import YahooFinanceSource


def _yfinance_available() -> bool:
    try:
        import yfinance  # noqa: F401

        return True
    except ImportError:
        return False


def check_env_flags() -> list[str]:
    failures: list[str] = []
    if os.environ.get("QUORUM_LLM_STUB", "").lower() in ("1", "true", "yes"):
        failures.append("QUORUM_LLM_STUB is set")
    if ingestion_stub_enabled():
        failures.append("QUORUM_INGESTION_STUB is set")
    elif not _yfinance_available():
        failures.append("yfinance is not installed (required when QUORUM_INGESTION_STUB=0)")
    if stub_mode_enabled():
        failures.append("LLM stub mode active (no provider keys or QUORUM_LLM_STUB)")
    gateway = LLMGateway()
    if gateway.is_stub:
        failures.append("LLMGateway reports stub mode")
    return failures


async def check_yahoo_live() -> list[str]:
    source = YahooFinanceSource()
    result = await source.fetch("AAPL")
    if result.stub:
        return ["Yahoo ingestion returned stub data"]
    if not result.items:
        return ["Yahoo ingestion returned no items"]
    return []


async def check_api_health(api_url: str) -> list[str]:
    url = f"{api_url.rstrip('/')}/api/v1/health"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        return [f"API health unreachable: {exc}"]
    if response.status_code != 200:
        return [f"API health HTTP {response.status_code}"]
    body = response.json()
    if body.get("status") != "ok":
        return [f"API health status not ok: {body}"]
    for key in ("db", "redis"):
        if body.get(key) != "up":
            return [f"API health {key}={body.get(key)!r}"]
    return []


async def main() -> int:
    parser = argparse.ArgumentParser(description="Quorum production preflight")
    parser.add_argument(
        "--api-url",
        default=os.environ.get("PREFLIGHT_API_URL", "https://new-code-fin-api.fly.dev"),
        help="Fly API base URL for health check",
    )
    parser.add_argument("--skip-remote", action="store_true", help="Skip API health check")
    args = parser.parse_args()

    settings = get_settings()
    print(f"app_env={settings.app_env}")
    print(f"demo_fast_runs={settings.demo_fast_runs}")
    print(f"clerk_configured={settings.clerk_configured}")
    print(f"r2_configured={bool(settings.r2_bucket and settings.r2_endpoint_url)}")

    failures = check_env_flags()
    try:
        failures.extend(await check_yahoo_live())
    except Exception as exc:
        failures.append(f"Yahoo fetch error: {exc}")

    if not args.skip_remote:
        failures.extend(await check_api_health(args.api_url))

    if failures:
        print("FAIL:")
        for item in failures:
            print(f"  - {item}")
        return 1

    print("OK: production preflight passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
