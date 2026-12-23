"""Create ``quorum_app``, the role the API and worker connect as, so RLS is enforced.

Until now the app connected as the database owner. On Neon that role (``neondb_owner``)
has BYPASSRLS, so every ``org_isolation`` policy was inert in production: isolation
rested on whichever repositories happened to filter by ``org_id``. Policies only bind a
role that is neither superuser, BYPASSRLS, nor (without FORCE) the table owner.

This migration creates the role and its grants. It does **not** give it a password or
LOGIN: that is set by hand per environment, and the password lives only in the secret
store (docs/DEPLOY.md, "Database roles"). The role created here is ``NOLOGIN`` until then,
so applying this revision changes nothing for a running app.

Grants:

* SELECT/INSERT/UPDATE/DELETE on every table in ``public`` except ``alembic_version``.
* ``audit_logs``: SELECT and INSERT only. The log is append-only by rule (CLAUDE.md);
  this makes the database refuse UPDATE and DELETE from the app as well.
* CREATE on schema ``public``, and ownership of the LangGraph checkpoint tables.
  ``AsyncPostgresSaver.setup()`` runs ``CREATE TABLE IF NOT EXISTS`` on every start,
  which Postgres refuses without CREATE on the schema even when the table exists, and
  LangGraph upgrades add ALTER TABLE / CREATE INDEX steps that need ownership. A refusal
  there does not crash the app: it falls back to an in-memory checkpointer, and resuming
  a paused run from another process silently stops working.
* Default privileges, so tables created by later migrations (run as the owner) get the
  same DML grants without each migration remembering to grant them. A later table that
  must be append-only has to REVOKE UPDATE, DELETE in its own migration.

The migrating role is made a member of ``quorum_app`` (INHERIT, SET): Postgres needs
that to hand it the checkpoint tables, and it keeps the owner able to use them if the
app is ever pointed back at the owner role.

Revision ID: 020_app_role
Revises: 019_run_source_review_requested
Create Date: 2026-12-23

"""

from collections.abc import Sequence

from alembic import op

revision: str = "020_app_role"
down_revision: str | Sequence[str] | None = "019_run_source_review_requested"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "quorum_app"
APPEND_ONLY_TABLES = ("audit_logs",)
CHECKPOINT_TABLES = (
    "checkpoint_migrations",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
)


def upgrade() -> None:
    op.execute(
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
            ELSIF EXISTS (
                SELECT FROM pg_roles
                WHERE rolname = '{APP_ROLE}' AND (rolsuper OR rolbypassrls)
            ) OR EXISTS (
                SELECT FROM pg_roles r
                WHERE (r.rolsuper OR r.rolbypassrls)
                  AND r.rolname <> '{APP_ROLE}'
                  AND pg_has_role('{APP_ROLE}', r.oid, 'MEMBER')
            ) THEN
                -- A role made by hand or by a console (Neon adds console roles to
                -- neon_superuser) can bypass RLS directly or via SET ROLE, and only a
                -- superuser could fix that here.
                RAISE EXCEPTION '{APP_ROLE} can bypass RLS (attribute or membership); fix it first';
            END IF;
        END $$
        """
    )
    op.execute(f"GRANT {APP_ROLE} TO CURRENT_USER WITH INHERIT TRUE, SET TRUE")

    op.execute(f"GRANT USAGE, CREATE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE ALL ON alembic_version FROM {APP_ROLE}")
    for table in APPEND_ONLY_TABLES:
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM {APP_ROLE}")

    for table in CHECKPOINT_TABLES:
        op.execute(
            f"""
            DO $$ BEGIN
                IF to_regclass('public.{table}') IS NOT NULL THEN
                    ALTER TABLE public.{table} OWNER TO {APP_ROLE};
                END IF;
            END $$
            """
        )

    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {APP_ROLE}"
    )
    # Hands back the checkpoint tables (and anything else the app created), then drops
    # every grant, so the role can be removed.
    op.execute(f"REASSIGN OWNED BY {APP_ROLE} TO CURRENT_USER")
    op.execute(f"DROP OWNED BY {APP_ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {APP_ROLE}")
