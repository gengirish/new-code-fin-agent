"""Single place where licensed-source evidence is tagged with its license terms.

Plan 5.2 rule 2 adds ``evidence.license`` / ``evidence.redistributable`` columns
(owned by a parallel change). Until those land this is a no-op, and once they do
every credentialed item gets them set here -- with no other code change.
"""

from __future__ import annotations

from quorum.domain.models import Evidence
from quorum.ingestion.base import SourceItem


def apply_license_fields(evidence: Evidence, item: SourceItem, *, vendor: str) -> None:
    """Mark ``evidence`` as customer-licensed ``vendor`` data (if the columns exist)."""
    # TODO(5.2 rule 2): drop the hasattr guards once the license columns are in the model.
    if hasattr(Evidence, "license"):
        evidence.license = f"customer_licensed:{vendor}"
    if hasattr(Evidence, "redistributable"):
        # Conservative default: not redistributable unless the vendor's terms say so.
        evidence.redistributable = bool(item.metadata.get("redistributable", False))
