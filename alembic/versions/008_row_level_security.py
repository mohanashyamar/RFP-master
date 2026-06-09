"""Postgres row-level security for tenant isolation.

Revision ID: 008
Revises: 007
Create Date: 2026-06-09

"""

from typing import Sequence, Union

from alembic import op

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""

_API_KEYS_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND EXISTS (
        SELECT 1 FROM api_key_orgs ako
        WHERE ako.key_id = api_keys.id
          AND ako.org_id = current_setting('app.current_org_id', true)
    )
"""

_PROJECTS_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND EXISTS (
        SELECT 1 FROM workspace_nodes wn
        WHERE wn.project_id = projects.project_id
          AND wn.org_id = current_setting('app.current_org_id', true)
    )
"""


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app') THEN
                CREATE ROLE smartd_app NOLOGIN NOINHERIT;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                CREATE ROLE smartd_admin NOLOGIN NOINHERIT BYPASSRLS;
            END IF;
        END $$
        """
    )
    op.execute(
        """
        DO $$
        DECLARE
            db_user TEXT := current_user;
        BEGIN
            EXECUTE format('GRANT smartd_app TO %I', db_user);
            EXECUTE format('GRANT smartd_admin TO %I', db_user);
        END $$
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    op.execute(
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    for table, policy_sql, policy_name in (
        ("user_org_grants", _ORG_POLICY, "user_org_grants_org_isolation"),
        ("workspace_nodes", _ORG_POLICY, "workspace_nodes_org_isolation"),
        ("api_key_orgs", _ORG_POLICY, "api_key_orgs_org_isolation"),
        ("api_keys", _API_KEYS_POLICY, "api_keys_org_isolation"),
        ("projects", _PROJECTS_POLICY, "projects_org_isolation"),
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            DROP POLICY IF EXISTS {policy_name} ON {table}
            """
        )
        op.execute(
            f"""
            CREATE POLICY {policy_name} ON {table}
            FOR ALL
            USING ({policy_sql})
            WITH CHECK ({policy_sql})
            """
        )


def downgrade() -> None:
    for table, policy_name in (
        ("projects", "projects_org_isolation"),
        ("api_keys", "api_keys_org_isolation"),
        ("api_key_orgs", "api_key_orgs_org_isolation"),
        ("workspace_nodes", "workspace_nodes_org_isolation"),
        ("user_org_grants", "user_org_grants_org_isolation"),
    ):
        op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP ROLE IF EXISTS smartd_app")
    op.execute("DROP ROLE IF EXISTS smartd_admin")
