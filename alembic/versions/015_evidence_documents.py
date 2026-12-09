"""Customer research uploads: ``research_documents`` plus evidence licence/span fields.

``research_documents`` is a tenant table (RLS in this migration). ``evidence`` gains
``license`` / ``redistributable`` (existing rows: public, redistributable), a nullable
``document_id`` reference and page/char offsets for spans extracted from an upload.

Revision ID: 015_evidence_documents
Revises: 011_evidence_published_at
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "015_evidence_documents"
down_revision: str | Sequence[str] | None = "014_decision_p_outperform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "research_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=1024), nullable=False),
        sa.Column(
            "tickers",
            postgresql.ARRAY(sa.String(length=32)),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("document_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_documents_org_id", "research_documents", ["org_id"])
    # Dedupe by content per org; a soft-deleted file may be uploaded again.
    op.create_index(
        "uq_research_documents_org_sha256",
        "research_documents",
        ["org_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute("ALTER TABLE research_documents ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY org_isolation ON research_documents
        FOR ALL
        USING (
            org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        WITH CHECK (
            org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        """
    )
    op.execute("ALTER TABLE research_documents FORCE ROW LEVEL SECURITY")

    op.add_column(
        "evidence",
        sa.Column("license", sa.String(length=100), server_default="public", nullable=False),
    )
    op.add_column(
        "evidence",
        sa.Column("redistributable", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "evidence", sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column("evidence", sa.Column("page", sa.Integer(), nullable=True))
    op.add_column("evidence", sa.Column("char_start", sa.Integer(), nullable=True))
    op.add_column("evidence", sa.Column("char_end", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_evidence_document_id", "evidence", "research_documents", ["document_id"], ["id"]
    )
    op.create_index("ix_evidence_document_id", "evidence", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_evidence_document_id", table_name="evidence")
    op.drop_constraint("fk_evidence_document_id", "evidence", type_="foreignkey")
    for column in ("char_end", "char_start", "page", "document_id", "redistributable", "license"):
        op.drop_column("evidence", column)
    op.execute("ALTER TABLE research_documents NO FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS org_isolation ON research_documents")
    op.execute("ALTER TABLE research_documents DISABLE ROW LEVEL SECURITY")
    op.drop_index("uq_research_documents_org_sha256", table_name="research_documents")
    op.drop_index("ix_research_documents_org_id", table_name="research_documents")
    op.drop_table("research_documents")
