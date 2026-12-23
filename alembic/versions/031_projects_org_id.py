"""Store project org_id so RLS visibility matches project creation.

Revision ID: 031
Revises: 030
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision: str = "031"
down_revision: str | None = "030"
branch_labels: str | None = None
depends_on: str | None = None

_PROJECTS_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND (
        projects.org_id = current_setting('app.current_org_id', true)
        OR EXISTS (
            SELECT 1 FROM workspace_nodes wn
            WHERE wn.project_id = projects.project_id
              AND wn.org_id = current_setting('app.current_org_id', true)
        )
    )
"""


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS org_id TEXT")
    op.execute(
        """
        UPDATE projects
        SET org_id = NULLIF(BTRIM(manifest->>'org_id'), '')
        WHERE org_id IS NULL
          AND NULLIF(BTRIM(manifest->>'org_id'), '') IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE projects
        SET org_id = NULLIF(BTRIM(manifest->'index'->>'tenant'), '')
        WHERE org_id IS NULL
          AND NULLIF(BTRIM(manifest->'index'->>'tenant'), '') IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE projects AS p
        SET org_id = wn.org_id
        FROM workspace_nodes AS wn
        WHERE p.org_id IS NULL
          AND wn.project_id = p.project_id
          AND wn.org_id IS NOT NULL
          AND BTRIM(wn.org_id) <> ''
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_projects_org_id ON projects (org_id)")
    op.execute("DROP POLICY IF EXISTS projects_org_isolation ON projects")
    op.execute(
        f"""
        CREATE POLICY projects_org_isolation ON projects
        FOR ALL
        USING ({_PROJECTS_POLICY})
        WITH CHECK ({_PROJECTS_POLICY})
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS projects_org_isolation ON projects")
    op.execute(
        """
        CREATE POLICY projects_org_isolation ON projects
        FOR ALL
        USING (
            current_setting('app.current_org_id', true) <> ''
            AND EXISTS (
                SELECT 1 FROM workspace_nodes wn
                WHERE wn.project_id = projects.project_id
                  AND wn.org_id = current_setting('app.current_org_id', true)
            )
        )
        WITH CHECK (
            current_setting('app.current_org_id', true) <> ''
            AND EXISTS (
                SELECT 1 FROM workspace_nodes wn
                WHERE wn.project_id = projects.project_id
                  AND wn.org_id = current_setting('app.current_org_id', true)
            )
        )
        """
    )
    op.execute("DROP INDEX IF EXISTS idx_projects_org_id")
    op.execute("ALTER TABLE projects DROP COLUMN IF EXISTS org_id")
