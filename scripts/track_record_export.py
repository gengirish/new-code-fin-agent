#!/usr/bin/env python3
"""Export the forward track record as JSONL, or verify an exported copy offline.

    python scripts/track_record_export.py --out build/track_record
    python scripts/track_record_export.py --verify-file build/track_record

Export writes ``entries.jsonl`` (the SHA-256 chain) and ``batches.jsonl`` (one sealed digest
per weekly run) for the org in TRACK_RECORD_ORG_ID, and verifies them before finishing.
It does not publish anything anywhere: pushing the files to a public repository is a
separate, pending decision (docs/TRACK_RECORD.md). ``--verify-file`` needs no database.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from quorum.domain.track_record import verify_batches, verify_chain


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def verify_dir(directory: Path) -> int:
    entries = _read_jsonl(directory / "entries.jsonl")
    batches = _read_jsonl(directory / "batches.jsonl")
    chain = verify_chain(entries)
    digests = verify_batches(batches, entries)
    print(f"entries: {chain.checked} checked, ok={chain.ok} {chain.reason or ''}".rstrip())
    print(f"batches: {digests.checked} checked, ok={digests.ok} {digests.reason or ''}".rstrip())
    if chain.ok and digests.ok and batches:
        print(f"latest batch digest: {batches[-1]['digest']}")
    return 0 if chain.ok and digests.ok else 1


async def export(out: Path) -> int:
    from quorum.config import get_settings
    from quorum.infra.db import dispose_engine, get_session_factory
    from quorum.services.track_record_service import TrackRecordService

    settings = get_settings()
    service = TrackRecordService(settings=settings)
    org_id = service.org_id()
    if org_id is None:
        print("TRACK_RECORD_ORG_ID is not set to a valid UUID", file=sys.stderr)
        return 2
    async with get_session_factory(settings)() as session:
        entries, batches = await service.export_rows(session, org_id)
    await dispose_engine()
    out.mkdir(parents=True, exist_ok=True)
    _write_jsonl(out / "entries.jsonl", entries)
    _write_jsonl(out / "batches.jsonl", batches)
    print(f"wrote {len(entries)} entries and {len(batches)} batches to {out}")
    return verify_dir(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="export from the database into this directory")
    group.add_argument("--verify-file", type=Path, help="verify an exported directory offline")
    args = parser.parse_args()
    if args.verify_file:
        return verify_dir(args.verify_file)
    return asyncio.run(export(args.out))


if __name__ == "__main__":
    sys.exit(main())
