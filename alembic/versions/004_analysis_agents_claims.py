"""Analysis runs, agent steps, debate transcripts, claims, and claim evidence.

Revision ID: 004_analysis_agents_claims
Revises: 003_market_ingestion_evidence
Create Date: 2026-07-04

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "004_analysis_agents_claims"
down_revision: Union[str, Sequence[str], None] = "003_market_ingestion_evidence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TENANT_TABLES = (
    "analysis_runs",
    "agent_steps",
    "debate_transcripts",
    "claims",
)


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


def _disable_tenant_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS org_isolation ON {table}")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def _enable_claim_evidence_rls() -> None:
    op.execute("ALTER TABLE claim_evidence ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY org_isolation ON claim_evidence
        FOR ALL
        USING (
            EXISTS (
                SELECT 1
                FROM claims c
                JOIN evidence e ON e.id = claim_evidence.evidence_id
                WHERE c.id = claim_evidence.claim_id
                  AND c.org_id = e.org_id
                  AND c.org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1
                FROM claims c
                JOIN evidence e ON e.id = claim_evidence.evidence_id
                WHERE c.id = claim_evidence.claim_id
                  AND c.org_id = e.org_id
                  AND c.org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        """
    )
    op.execute("ALTER TABLE claim_evidence FORCE ROW LEVEL SECURITY")


def _disable_claim_evidence_rls() -> None:
    op.execute("ALTER TABLE claim_evidence NO FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS org_isolation ON claim_evidence")
    op.execute("ALTER TABLE claim_evidence DISABLE ROW LEVEL SECURITY")


def upgrade() -> None:
    op.create_table(
        "analysis_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticker_symbol", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("mode", sa.String(length=10), nullable=False, server_default="live"),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("conviction", sa.Float(), nullable=True),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_runs_org_id", "analysis_runs", ["org_id"])
    op.create_index("ix_analysis_runs_ticker_symbol", "analysis_runs", ["ticker_symbol"])

    op.create_table(
        "agent_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column(
            "output",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"]),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_steps_org_id", "agent_steps", ["org_id"])
    op.create_index("ix_agent_steps_analysis_run_id", "agent_steps", ["analysis_run_id"])

    op.create_table(
        "debate_transcripts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("debate_type", sa.String(length=20), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"]),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_debate_transcripts_org_id", "debate_transcripts", ["org_id"])
    op.create_index(
        "ix_debate_transcripts_analysis_run_id", "debate_transcripts", ["analysis_run_id"]
    )

    op.create_table(
        "claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent", sa.String(length=100), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("stance", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"]),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_claims_org_id", "claims", ["org_id"])
    op.create_index("ix_claims_analysis_run_id", "claims", ["analysis_run_id"])

    op.create_table(
        "claim_evidence",
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["claim_id"], ["claims.id"]),
        sa.ForeignKeyConstraint(["evidence_id"], ["evidence.id"]),
        sa.PrimaryKeyConstraint("claim_id", "evidence_id"),
    )
    op.create_index("ix_claim_evidence_evidence_id", "claim_evidence", ["evidence_id"])

    op.add_column(
        "evidence",
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_evidence_analysis_run_id",
        "evidence",
        "analysis_runs",
        ["analysis_run_id"],
        ["id"],
    )
    op.create_index("ix_evidence_analysis_run_id", "evidence", ["analysis_run_id"])

    for table in _TENANT_TABLES:
        _enable_tenant_rls(table)
    _enable_claim_evidence_rls()


def downgrade() -> None:
    _disable_claim_evidence_rls()
    for table in reversed(_TENANT_TABLES):
        _disable_tenant_rls(table)

    op.drop_index("ix_evidence_analysis_run_id", table_name="evidence")
    op.drop_constraint("fk_evidence_analysis_run_id", "evidence", type_="foreignkey")
    op.drop_column("evidence", "analysis_run_id")

    op.drop_index("ix_claim_evidence_evidence_id", table_name="claim_evidence")
    op.drop_table("claim_evidence")

    op.drop_index("ix_claims_analysis_run_id", table_name="claims")
    op.drop_index("ix_claims_org_id", table_name="claims")
    op.drop_table("claims")

    op.drop_index("ix_debate_transcripts_analysis_run_id", table_name="debate_transcripts")
    op.drop_index("ix_debate_transcripts_org_id", table_name="debate_transcripts")
    op.drop_table("debate_transcripts")

    op.drop_index("ix_agent_steps_analysis_run_id", table_name="agent_steps")
    op.drop_index("ix_agent_steps_org_id", table_name="agent_steps")
    op.drop_table("agent_steps")

    op.drop_index("ix_analysis_runs_ticker_symbol", table_name="analysis_runs")
    op.drop_index("ix_analysis_runs_org_id", table_name="analysis_runs")
    op.drop_table("analysis_runs")
