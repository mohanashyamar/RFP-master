"""Enforce FORCE ROW LEVEL SECURITY across all org-scoped tables (idempotent).

Revision ID: 041
Revises: 040
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "041"
down_revision: str | None = "040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_POLICY_EXPR = (
    "current_setting('app.current_org_id', true) <> '' "
    "AND org_id = current_setting('app.current_org_id', true)"
)

_METADATA_STALE_POLICY_EXPR = (
    "current_setting('app.current_org_id', true) <> '' "
    "AND EXISTS ("
    "SELECT 1 FROM projects p "
    "WHERE p.project_id = metadata_stale_projects.project_id "
    "AND p.org_id = current_setting('app.current_org_id', true)"
    ")"
)

_API_KEY_AUDIT_POLICY_EXPR = (
    "current_setting('app.current_org_id', true) <> '' "
    "AND EXISTS ("
    "SELECT 1 FROM api_key_orgs ako "
    "WHERE ako.key_id = api_key_audit_log.key_id "
    "AND ako.org_id = current_setting('app.current_org_id', true)"
    ")"
)

# Newly covered org-scoped tables that lacked RLS policies prior to 041.
_NEW_POLICY_TABLES: tuple[tuple[str, str, str], ...] = (
    ("organizations", "organizations_org_isolation", _ORG_POLICY_EXPR),
    ("metadata_stale_projects", "metadata_stale_projects_org_isolation", _METADATA_STALE_POLICY_EXPR),
    ("api_key_audit_log", "api_key_audit_log_org_isolation", _API_KEY_AUDIT_POLICY_EXPR),
)

# All org-scoped tables across migrations 001-040 (plus optional co-located vector tables).
# Idempotently ensures ENABLE + FORCE ROW LEVEL SECURITY is active on every one.
_ALL_FORCE_RLS_TABLES: tuple[str, ...] = (
    "organizations",
    "metadata_stale_projects",
    "api_key_audit_log",
    "user_org_grants",
    "workspace_nodes",
    "api_key_orgs",
    "api_keys",
    "projects",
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
    "model_catalog",
    "vector_db_catalog",
    "org_sso_config",
    "sso_login_attempts",
    "saml_seen_assertions",
    "org_invitations",
    "social_login_attempts",
    "user_social_identities",
    "user_identities",
    "consumed_exchange_tokens",
    "user_mfa_recovery_codes",
    "auth_email_codes",
    "social_pending_actions",
    "auth_lockouts",
    "kb_chunks",
    "kb_vector_indexes",
)


def _enable_force_rls_sql(table: str) -> str:
    return f"""
DO $$
BEGIN
    IF to_regclass('public.{table}') IS NOT NULL THEN
        EXECUTE 'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY';
        EXECUTE 'ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY';
    END IF;
END $$;
"""


def _ensure_policy_sql(table: str, policy: str, expr: str) -> str:
    escaped_expr = expr.replace("'", "''")
    return f"""
DO $$
BEGIN
    IF to_regclass('public.{table}') IS NOT NULL THEN
        EXECUTE 'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY';
        EXECUTE 'ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY';
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = '{table}'
              AND policyname = '{policy}'
        ) THEN
            EXECUTE 'CREATE POLICY {policy} ON public.{table} FOR ALL USING ({escaped_expr}) WITH CHECK ({escaped_expr})';
        END IF;
    END IF;
END $$;
"""


def upgrade() -> None:
    for table, policy, expr in _NEW_POLICY_TABLES:
        op.execute(_ensure_policy_sql(table, policy, expr))

    for table in _ALL_FORCE_RLS_TABLES:
        op.execute(_enable_force_rls_sql(table))

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
               AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin;
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for table, policy, _expr in reversed(_NEW_POLICY_TABLES):
        op.execute(
            f"""
            DO $$
            BEGIN
                IF to_regclass('public.{table}') IS NOT NULL THEN
                    EXECUTE 'DROP POLICY IF EXISTS {policy} ON public.{table}';
                    EXECUTE 'ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY';
                    EXECUTE 'ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY';
                END IF;
            END $$;
            """
        )
