"""Per-run research record: canonical form and content hash.

A research record is the file a CCO or IC can be handed for one analysis run: what was
claimed, on what evidence, what argued against it, which models produced it, who approved
the decision, and what it cost. Pure functions only; the service layer loads the data.

The hash covers only facts fixed once the run completed. Fields that change later
(``shipped_to``, outcomes, lessons) are left out, so re-exporting an unchanged run gives
the same ``content_sha256`` and a later export can be shown to match an earlier one.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any
from uuid import UUID

RECORD_SCHEMA_VERSION = "1"

RECORD_DISCLAIMER = (
    "This is research tooling, not investment advice. Past performance does not guarantee "
    "future results. Quorum output is intended for human review before investment committee "
    "or client use."
)

_MODE_WARNINGS = {
    "stub": (
        "STUB MODE: this run used deterministic placeholder output, not live models or data. "
        "Do not rely on it as research."
    ),
    "degraded": (
        "DEGRADED: live models, but some evidence was placeholder data. Check evidence items "
        "marked stub before relying on claims that cite them."
    ),
}


def mode_warning(mode: str) -> str | None:
    """Warning to show for a run that is not fully live (unknown modes get the stub text)."""
    if mode == "live":
        return None
    return _MODE_WARNINGS.get(mode, _MODE_WARNINGS["stub"])


def _json_default(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    msg = f"Unserializable value in research record: {type(value).__name__}"
    raise TypeError(msg)


def canonical_json(record: dict[str, Any]) -> str:
    """Deterministic JSON: sorted keys, no whitespace, UUIDs and datetimes as strings."""
    return json.dumps(
        record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def content_hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(record).encode("utf-8")).hexdigest()


def normalize_record(record: dict[str, Any]) -> dict[str, Any]:
    """Round-trip through canonical JSON so the returned dict is exactly what was hashed."""
    return json.loads(canonical_json(record))


def build_envelope(
    record: dict[str, Any],
    *,
    exported_at: datetime,
    exported_by: UUID | None,
) -> dict[str, Any]:
    """Wrap a record with export metadata. Only ``record`` is covered by the hash."""
    normalized = normalize_record(record)
    return {
        "schema_version": RECORD_SCHEMA_VERSION,
        "content_sha256": content_hash(normalized),
        "hash_covers": "record",
        "exported_at": exported_at.isoformat(),
        "exported_by": str(exported_by) if exported_by else None,
        "record": normalized,
    }


def verify_envelope(envelope: dict[str, Any]) -> bool:
    """True when ``record`` still hashes to the envelope's ``content_sha256``."""
    record = envelope.get("record")
    if not isinstance(record, dict):
        return False
    return content_hash(record) == envelope.get("content_sha256")
