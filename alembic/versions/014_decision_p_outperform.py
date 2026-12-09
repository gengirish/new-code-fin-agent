"""Scoreable forecast on decisions, plus the append-only forward track record.

* ``decisions.p_outperform`` (+ flags, finalization source): the PM's probability that the
  ticker beats its benchmark over 3 months.
* ``track_record_entries``: SHA-256 hash chain of track-record decisions.
* ``track_record_batches``: one sealed digest per weekly run.
* ``track_record_snapshots``: nightly scoring aggregates.

All three track-record tables are tenant tables (org_id + FORCE RLS) and append-only:
a trigger rejects UPDATE, DELETE and TRUNCATE.

Revision ID: 014_decision_p_outperform
Revises: 011_evidence_published_at
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "014_decision_p_outperform"
down_revision: str | Sequence[str] | None = "011_evidence_published_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("track_record_entries", "track_record_batches", "track_record_snapshots")


def _enable_tenant_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY org_isolation ON {table}
        FOR ALL
        USING (
            org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        WITH CHECK (
            org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        """
    )
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def _append_only(table: str) -> None:
    op.execute(
        f"""
        CREATE TRIGGER {table}_append_only
        BEFORE UPDATE OR DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION track_record_reject_mutation()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {table}_no_truncate
        BEFORE TRUNCATE ON {table}
        FOR EACH STATEMENT EXECUTE FUNCTION track_record_reject_mutation()
        """
    )


def upgrade() -> None:
    op.add_column("decisions", sa.Column("p_outperform", sa.Float(), nullable=True))
    op.add_column(
        "decisions",
        sa.Column(
            "p_outperform_flags",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("decisions", sa.Column("finalization_source", sa.String(40), nullable=True))
    op.create_check_constraint(
        "ck_decisions_p_outperform_range",
        "decisions",
        "p_outperform IS NULL OR (p_outperform >= 0 AND p_outperform <= 1)",
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION track_record_reject_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only: % rejected', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )

    op.create_table(
        "track_record_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("batch_id", sa.String(16), nullable=False),
        sa.Column("decision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticker", sa.String(32), nullable=False),
        sa.Column("rating", sa.String(20), nullable=False),
        sa.Column("p_outperform", sa.Float(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model_routes", postgresql.JSONB(), nullable=False),
        sa.Column("universe_version", sa.String(32), nullable=False),
        sa.Column("finalization_source", sa.String(40), nullable=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("entry_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["decision_id"], ["decisions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "seq", name="uq_track_record_entries_org_seq"),
        sa.UniqueConstraint("org_id", "prev_hash", name="uq_track_record_entries_org_prev"),
        sa.UniqueConstraint("org_id", "decision_id", name="uq_track_record_entries_decision"),
        sa.UniqueConstraint(
            "org_id", "batch_id", "ticker", name="uq_track_record_entries_batch_ticker"
        ),
    )
    op.create_index("ix_track_record_entries_org_id", "track_record_entries", ["org_id"])

    op.create_table(
        "track_record_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(16), nullable=False),
        sa.Column("universe_version", sa.String(32), nullable=False),
        sa.Column("first_seq", sa.BigInteger(), nullable=True),
        sa.Column("last_seq", sa.BigInteger(), nullable=True),
        sa.Column("entry_count", sa.Integer(), nullable=False),
        sa.Column("head_hash", sa.String(64), nullable=False),
        sa.Column("prev_digest", sa.String(64), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column(
            "missing_tickers",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "batch_id", name="uq_track_record_batches_batch"),
        sa.UniqueConstraint("org_id", "seq", name="uq_track_record_batches_seq"),
    )
    op.create_index("ix_track_record_batches_org_id", "track_record_batches", ["org_id"])

    op.create_table(
        "track_record_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_track_record_snapshots_org_id", "track_record_snapshots", ["org_id"])

    for table in _TABLES:
        _enable_tenant_rls(table)
        _append_only(table)


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS track_record_reject_mutation()")
    op.drop_constraint("ck_decisions_p_outperform_range", "decisions", type_="check")
    op.drop_column("decisions", "finalization_source")
    op.drop_column("decisions", "p_outperform_flags")
    op.drop_column("decisions", "p_outperform")
