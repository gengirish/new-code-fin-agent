#!/usr/bin/env python3
"""Verify live LLM + real ingestion mode (no stub flags)."""

from __future__ import annotations

import asyncio
import sys

from quorum.agents.llm_gateway import LLMGateway, stub_mode_enabled
from quorum.ingestion.base import ingestion_stub_enabled
from quorum.ingestion.yahoo import YahooFinanceSource


def check_flags() -> bool:
    llm_stub = stub_mode_enabled()
    ingestion_stub = ingestion_stub_enabled()
    gateway = LLMGateway()
    print(f"llm_stub={llm_stub}")
    print(f"ingestion_stub={ingestion_stub}")
    print(f"gateway_stub={gateway.is_stub}")
    return not llm_stub and not ingestion_stub and not gateway.is_stub


async def check_yahoo() -> bool:
    source = YahooFinanceSource()
    result = await source.fetch("AAPL")
    print(f"yahoo_stub={result.stub} items={len(result.items)}")
    if result.stub:
        return False
    if not result.items:
        print("yahoo returned no items")
        return False
    sample = result.items[0].content[:120]
    print(f"yahoo_sample={sample!r}")
    return True


async def main() -> int:
    ok = check_flags()
    if not ok:
        print("FAIL: stub flags still enabled")
        return 1
    try:
        yahoo_ok = await check_yahoo()
    except Exception as exc:
        print(f"FAIL: yahoo fetch error: {exc}")
        return 1
    if not yahoo_ok:
        print("FAIL: yahoo returned stub or empty data")
        return 1
    print("OK: live mode verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
