"""Add connector sources, sync runs, and synced items tables with FORCE ROW LEVEL SECURITY.

Revision ID: 043
Revises: 042
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "043"
down_revision: str | None = "042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_POLICY_EXPR = (
    "current_setting('app.current_org_id', true) <> '' "
    "AND org_id = current_setting('app.current_org_id', true)"
)

_TABLES: tuple[tuple[str, str], ...] = (
    ("connector_sources", "connector_sources_org_isolation"),
    ("connector_sync_runs", "connector_sync_runs_org_isolation"),
    ("connector_synced_items", "connector_synced_items_org_isolation"),
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.connector_sources (
            connector_id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            connector_type TEXT NOT NULL,
            name TEXT NOT NULL,
            config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            credentials_enc TEXT NOT NULL DEFAULT '',
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            sync_interval_minutes INTEGER NOT NULL DEFAULT 0,
            cursor_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            last_sync_status TEXT NOT NULL DEFAULT 'never',
            last_sync_at TIMESTAMPTZ,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_connector_sources_org_project
            ON public.connector_sources (org_id, project_id, created_at DESC);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.connector_sync_runs (
            run_id TEXT PRIMARY KEY,
            connector_id TEXT NOT NULL REFERENCES public.connector_sources(connector_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'completed',
            full_sync BOOLEAN NOT NULL DEFAULT FALSE,
            items_seen INTEGER NOT NULL DEFAULT 0,
            items_added INTEGER NOT NULL DEFAULT 0,
            items_updated INTEGER NOT NULL DEFAULT 0,
            items_skipped INTEGER NOT NULL DEFAULT 0,
            items_deleted INTEGER NOT NULL DEFAULT 0,
            errors_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            triggered_by TEXT NOT NULL DEFAULT '',
            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_connector_sync_runs_connector
            ON public.connector_sync_runs (org_id, project_id, connector_id, started_at DESC);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.connector_synced_items (
            item_id TEXT PRIMARY KEY,
            connector_id TEXT NOT NULL REFERENCES public.connector_sources(connector_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            external_id TEXT NOT NULL,
            content_hash TEXT NOT NULL DEFAULT '',
            doc_name TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            visibility TEXT NOT NULL DEFAULT 'open',
            acl_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            last_synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE(connector_id, external_id)
        );
        CREATE INDEX IF NOT EXISTS idx_connector_synced_items_lookup
            ON public.connector_synced_items (org_id, project_id, connector_id, external_id);
        """
    )

    escaped = _ORG_POLICY_EXPR.replace("'", "''")
    for table, policy in _TABLES:
        op.execute(
            f"""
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
                        EXECUTE 'CREATE POLICY {policy} ON public.{table} USING ({escaped}) WITH CHECK ({escaped})';
                    END IF;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    for table, policy in reversed(_TABLES):
        op.execute(
            f"""
            DO $$
            BEGIN
                IF to_regclass('public.{table}') IS NOT NULL THEN
                    EXECUTE 'DROP POLICY IF EXISTS {policy} ON public.{table}';
                    EXECUTE 'ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY';
                    EXECUTE 'ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY';
                END IF;
            END
            $$;
            """
        )
    op.execute("DROP TABLE IF EXISTS public.connector_synced_items CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.connector_sync_runs CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.connector_sources CASCADE;")
