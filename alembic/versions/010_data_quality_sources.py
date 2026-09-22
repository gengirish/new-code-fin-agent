"""Record where synthetic data entered runs, outcomes and lessons.

Adds ``analysis_runs.data_quality``, ``outcomes.returns_source`` and
``lessons.embedding_source``. Existing outcome/lesson rows stay NULL ("unlabeled"):
these tables use FORCE ROW LEVEL SECURITY, so a cross-org backfill here could see
no rows. Label them with ``scripts/backfill_data_sources.py``, which runs per org.

Revision ID: 010_data_quality_sources
Revises: 009_outcome_benchmark_symbol
Create Date: 2026-09-21

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "010_data_quality_sources"
down_revision: str | Sequence[str] | None = "009_outcome_benchmark_symbol"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "analysis_runs",
        sa.Column(
            "data_quality",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column("outcomes", sa.Column("returns_source", sa.String(length=20), nullable=True))
    op.add_column("lessons", sa.Column("embedding_source", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("lessons", "embedding_source")
    op.drop_column("outcomes", "returns_source")
    op.drop_column("analysis_runs", "data_quality")
