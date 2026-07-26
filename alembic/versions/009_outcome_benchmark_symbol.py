"""Add benchmark_symbol to outcomes.

Revision ID: 009_outcome_benchmark_symbol
Revises: 008_decision_shipped_fields
Create Date: 2026-07-21

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "009_outcome_benchmark_symbol"
down_revision: str | Sequence[str] | None = "008_decision_shipped_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("outcomes", sa.Column("benchmark_symbol", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("outcomes", "benchmark_symbol")
