"""Single place where licensed-source evidence is tagged with its license terms.

Sets ``evidence.license`` / ``evidence.redistributable`` (plan 5.2 rule 2) for every
credentialed item, so shared reports and the MCP server withhold the span text.
"""

from __future__ import annotations

from quorum.domain.models import Evidence
from quorum.ingestion.base import SourceItem


def apply_license_fields(evidence: Evidence, item: SourceItem, *, vendor: str) -> None:
    """Mark ``evidence`` as customer-licensed ``vendor`` data."""
    evidence.license = f"customer_licensed:{vendor}"
    # Conservative default: not redistributable unless the vendor's terms say so.
    evidence.redistributable = bool(item.metadata.get("redistributable", False))
