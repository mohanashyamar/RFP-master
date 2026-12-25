"""Add Golden Dataset evaluation tables with FORCE ROW LEVEL SECURITY.

Revision ID: 042
Revises: 041
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "042"
down_revision: str | None = "041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_POLICY_EXPR = (
    "current_setting('app.current_org_id', true) <> '' "
    "AND org_id = current_setting('app.current_org_id', true)"
)

_TABLES: tuple[tuple[str, str], ...] = (
    ("eval_golden_datasets", "eval_golden_datasets_org_isolation"),
    ("eval_golden_items", "eval_golden_items_org_isolation"),
    ("eval_golden_runs", "eval_golden_runs_org_isolation"),
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.eval_golden_datasets (
            dataset_id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_eval_golden_datasets_org_project
            ON public.eval_golden_datasets (org_id, project_id, created_at DESC);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.eval_golden_items (
            item_id TEXT PRIMARY KEY,
            dataset_id TEXT NOT NULL REFERENCES public.eval_golden_datasets(dataset_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            question TEXT NOT NULL,
            expected_answer TEXT NOT NULL DEFAULT '',
            expected_sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            tags_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_eval_golden_items_dataset
            ON public.eval_golden_items (org_id, project_id, dataset_id, created_at ASC);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.eval_golden_runs (
            run_id TEXT PRIMARY KEY,
            dataset_id TEXT NOT NULL REFERENCES public.eval_golden_datasets(dataset_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'completed',
            top_k INTEGER NOT NULL DEFAULT 5,
            item_count INTEGER NOT NULL DEFAULT 0,
            metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            gate_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            regression_delta_json JSONB,
            items_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_eval_golden_runs_org_project
            ON public.eval_golden_runs (org_id, project_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_eval_golden_runs_dataset
            ON public.eval_golden_runs (org_id, project_id, dataset_id, created_at DESC);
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
                        EXECUTE 'CREATE POLICY {policy} ON public.{table} FOR ALL USING ({escaped}) WITH CHECK ({escaped})';
                    END IF;
                END IF;
            END $$;
            """
        )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
               AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                    ON TABLE public.eval_golden_datasets, public.eval_golden_items, public.eval_golden_runs
                    TO smartd_app, smartd_admin;
            END IF;
        END $$;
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
            END $$;
            """
        )
    op.execute("DROP TABLE IF EXISTS public.eval_golden_runs;")
    op.execute("DROP TABLE IF EXISTS public.eval_golden_items;")
    op.execute("DROP TABLE IF EXISTS public.eval_golden_datasets;")
