"""Add shipped_to and shipped_at to decisions.

Revision ID: 008_decision_shipped_fields
Revises: 007_billing_compliance
Create Date: 2026-07-07

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "008_decision_shipped_fields"
down_revision: str | Sequence[str] | None = "007_billing_compliance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("decisions", sa.Column("shipped_to", sa.String(length=20), nullable=True))
    op.add_column("decisions", sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("decisions", "shipped_at")
    op.drop_column("decisions", "shipped_to")
