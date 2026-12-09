"""API-key authentication: pre-auth lookup policy and prefix index.

``api_keys.last_used_at`` already exists (migration 001), so no column is added.
What key authentication does need is a way to find the key row *before* the org is
known: ``api_keys`` has FORCE ROW LEVEL SECURITY keyed on ``app.current_org_id``, so
an unauthenticated lookup would see nothing under a non-bypass role.

The extra policy is SELECT-only and matches a single row, and only when the session
has set ``app.api_key_hash`` to that row's SHA-256 hash -- i.e. the caller already
holds the secret. Every other policy (and write path) is unchanged; after the
lookup the request switches to the normal org context.

Revision ID: 017_api_key_last_used
Revises: 011_evidence_published_at
Create Date: 2026-12-09

"""

from collections.abc import Sequence

from alembic import op

revision: str = "017_api_key_last_used"
down_revision: str | Sequence[str] | None = "011_evidence_published_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS api_key_lookup ON api_keys")
    op.execute(
        """
        CREATE POLICY api_key_lookup ON api_keys
        FOR SELECT
        USING (
            key_hash = NULLIF(current_setting('app.api_key_hash', true), '')
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON api_keys (key_prefix)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_api_keys_key_prefix")
    op.execute("DROP POLICY IF EXISTS api_key_lookup ON api_keys")
