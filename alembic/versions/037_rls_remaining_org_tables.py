"""Enable and force Postgres RLS on remaining org-scoped tables (migrations 010-028).

Revision ID: 037
Revises: 036
Create Date: 2026-12-25
"""

from __future__ import annotations

from alembic import op

revision: str = "037"
down_revision: str | None = "036"
branch_labels: str | None = None
depends_on: str | None = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""

_GLOBAL_OR_ORG_SELECT_POLICY = """
    org_id IS NULL
    OR (
        current_setting('app.current_org_id', true) <> ''
        AND org_id = current_setting('app.current_org_id', true)
    )
"""

_STRICT_ORG_TABLES: tuple[str, ...] = (
    "data_audit_log",
    "ingest_documents",
    "vector_backend_config",
    "org_rate_limit_config",
    "org_ingest_config",
    "org_webhook_config",
    "org_feature_flags",
    "org_security_config",
    "org_connector_catalog",
    "org_bm25_config",
    "org_telemetry_config",
    "org_custom_roles",
    "org_retrieval_config",
    "org_prompt_config",
    "org_collection_prompts",
)

_SHARED_CATALOG_TABLES: tuple[str, ...] = (
    "model_catalog",
    "vector_db_catalog",
)

_REGRANT_SQL = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
        GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin;
    END IF;
END $$
"""


def upgrade() -> None:
    for table in _STRICT_ORG_TABLES:
        policy = f"{table}_org_isolation"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(
            f"""
            CREATE POLICY {policy} ON {table}
            FOR ALL
            USING ({_ORG_POLICY})
            WITH CHECK ({_ORG_POLICY})
            """
        )

    for table in _SHARED_CATALOG_TABLES:
        select_policy = f"{table}_org_or_global_select"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {select_policy} ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_insert ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_update ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_delete ON {table}")
        op.execute(
            f"""
            CREATE POLICY {select_policy} ON {table}
            FOR SELECT
            USING ({_GLOBAL_OR_ORG_SELECT_POLICY})
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_org_insert ON {table}
            FOR INSERT
            WITH CHECK ({_ORG_POLICY})
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_org_update ON {table}
            FOR UPDATE
            USING ({_ORG_POLICY})
            WITH CHECK ({_ORG_POLICY})
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_org_delete ON {table}
            FOR DELETE
            USING ({_ORG_POLICY})
            """
        )

    op.execute(_REGRANT_SQL)


def downgrade() -> None:
    for table in reversed(_SHARED_CATALOG_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_org_delete ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_update ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_insert ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_org_or_global_select ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    for table in reversed(_STRICT_ORG_TABLES):
        policy = f"{table}_org_isolation"
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
