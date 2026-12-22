"""Add ``analysis_runs.source`` and ``analysis_runs.review_requested_at`` (QA D9, option a).

``source`` records who started the run (``api``, ``watchlist_autopilot``, ``track_record``);
until now it lived only in audit metadata. ``review_requested_at`` is when the graph paused
for human review. The hourly auto-approval sweep selects on both.

Additive. **No backfill, on purpose:** runs created before this revision keep
``source = NULL`` and ``review_requested_at = NULL``, so the sweep never touches them. That
leaves the existing ``awaiting_review`` backlog exactly as it is; what to do with it is an
open product decision (D9 memo, question 3). No RLS change: both columns live on an
existing table whose policies already apply.

Revision ID: 019_run_source_review_requested
Revises: 018_claim_evidence_fallback
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "019_run_source_review_requested"
down_revision: str | Sequence[str] | None = "018_claim_evidence_fallback"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("analysis_runs", sa.Column("source", sa.String(40), nullable=True))
    op.add_column(
        "analysis_runs",
        sa.Column("review_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_analysis_runs_autopilot_review",
        "analysis_runs",
        ["org_id", "review_requested_at"],
        postgresql_where=sa.text(
            "status = 'awaiting_review' AND source = 'watchlist_autopilot'"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_analysis_runs_autopilot_review", table_name="analysis_runs")
    op.drop_column("analysis_runs", "review_requested_at")
    op.drop_column("analysis_runs", "source")
