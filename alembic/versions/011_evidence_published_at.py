"""Add ``evidence.published_at`` — the point-in-time key for past-dated runs.

Backfilled from metadata (news ``published_at``, social ``posted_at``, SEC
``filing_date``, OHLCV bar ``date``). The key rules are a frozen copy of
``quorum.domain.evidence_time`` as of this revision, so later edits to that
module cannot change what this migration writes. The
evidence table uses FORCE ROW LEVEL SECURITY, so the backfill runs once per org
with ``app.current_org_id`` set transaction-locally; RLS is left untouched.

Revision ID: 011_evidence_published_at
Revises: 010_data_quality_sources
Create Date: 2026-09-22

"""

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time
from email.utils import parsedate_to_datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "011_evidence_published_at"
down_revision: str | Sequence[str] | None = "010_data_quality_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BATCH = 1000

_KEYS_BY_TYPE: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(
        ("news", "news_aggregator", "transcripts"), ("published_at", "published_at_raw")
    ),
    **dict.fromkeys(("social", "reddit", "stocktwits"), ("posted_at", "created_at", "created_utc")),
    **dict.fromkeys(("sec_edgar", "sec_filing", "sec"), ("filing_date", "filed_at")),
    **dict.fromkeys(("yahoo_finance", "price", "market"), ("date",)),
}
_GENERIC_KEYS = ("published_at", "posted_at", "created_at", "filing_date", "filed_at", "date")


def _parse(value: Any) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=UTC)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00") if text.endswith("Z") else text)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def evidence_published_at(source_type: str, metadata: Mapping[str, Any] | None) -> datetime | None:
    if not metadata:
        return None
    keys = _KEYS_BY_TYPE.get((source_type or "").lower(), ())
    for key in (*keys, *_GENERIC_KEYS):
        parsed = _parse(metadata.get(key))
        if parsed is not None:
            return parsed
    return None


def _backfill() -> None:
    bind = op.get_bind()
    org_ids = [row[0] for row in bind.execute(sa.text("SELECT id FROM organizations"))]
    update = sa.text("UPDATE evidence SET published_at = :published_at WHERE id = :id")
    for org_id in org_ids:
        bind.execute(
            sa.text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(org_id)},
        )
        rows = bind.execute(
            sa.text(
                "SELECT id, source_type, metadata FROM evidence "
                "WHERE org_id = :oid AND published_at IS NULL"
            ),
            {"oid": org_id},
        ).fetchall()
        params = []
        for evidence_id, source_type, metadata in rows:
            published = evidence_published_at(source_type, metadata)
            if published is not None:
                params.append({"id": evidence_id, "published_at": published})
        for start in range(0, len(params), _BATCH):
            bind.execute(update, params[start : start + _BATCH])
    bind.execute(sa.text("SELECT set_config('app.current_org_id', '', true)"))


def upgrade() -> None:
    op.add_column(
        "evidence",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_evidence_published_at", "evidence", ["published_at"])
    _backfill()


def downgrade() -> None:
    op.drop_index("ix_evidence_published_at", table_name="evidence")
    op.drop_column("evidence", "published_at")
