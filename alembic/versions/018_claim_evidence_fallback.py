"""Add ``claims.evidence_fallback``: marks refs the sanitizer attached, not the model.

When every evidence id a model cites is unknown, ``sanitize_claim_evidence`` attaches
the run's first evidence item so the claim keeps a real ref. That ref is a placeholder,
not a citation, and the UI labels it separately (QA demo follow-up to D2).

Additive and backward compatible: existing rows get ``false``. For runs written before
this revision the flag is unknown, not "cited". No backfill and no RLS change (the
column lives on an existing table whose policies already apply).

Revision ID: 018_claim_evidence_fallback
Revises: 017_api_key_last_used (originally 012 on this branch; re-chained after merging main)
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "018_claim_evidence_fallback"
down_revision: str | Sequence[str] | None = "017_api_key_last_used"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "claims",
        sa.Column("evidence_fallback", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("claims", "evidence_fallback")
