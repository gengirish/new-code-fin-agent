"""Force RLS for table owner and fix tenant policies.

Revision ID: 002_force_rls
Revises: 001_initial_tenant_schema
Create Date: 2026-07-04

"""

from typing import Sequence, Union

from alembic import op

revision: str = "002_force_rls"
down_revision: Union[str, Sequence[str], None] = "001_initial_tenant_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TENANT_TABLES = ("memberships", "api_keys", "audit_logs")


def upgrade() -> None:
    # Organizations are the tenant root — no org_id column; skip RLS here.
    op.execute("DROP POLICY IF EXISTS org_isolation ON organizations")
    op.execute("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY")

    for table in _TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS org_isolation ON {table}")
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


def downgrade() -> None:
    for table in _TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS org_isolation ON {table}")
        op.execute(
            f"""
            CREATE POLICY org_isolation ON {table}
            USING (org_id = current_setting('app.current_org_id')::uuid)
            """
        )

    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY org_isolation ON organizations
        USING (id = current_setting('app.current_org_id')::uuid)
        """
    )
