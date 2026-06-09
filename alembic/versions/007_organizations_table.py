"""Organizations table, api_key_orgs join table, and FK anchors.

Revision ID: 007
Revises: 006
Create Date: 2026-06-09

"""

from typing import Sequence, Union

from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS organizations (
            org_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            is_active BOOLEAN NOT NULL DEFAULT true
        )
        """
    )
    op.execute(
        """
        INSERT INTO organizations (org_id, display_name)
        SELECT DISTINCT org_id, org_id
        FROM workspace_nodes
        WHERE org_id IS NOT NULL AND btrim(org_id) <> ''
        ON CONFLICT (org_id) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO organizations (org_id, display_name)
        SELECT DISTINCT org_id, org_id
        FROM user_org_grants
        WHERE org_id IS NOT NULL AND btrim(org_id) <> ''
        ON CONFLICT (org_id) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO organizations (org_id, display_name)
        SELECT DISTINCT elem, elem
        FROM api_keys k,
             jsonb_array_elements_text(
                 CASE
                     WHEN jsonb_typeof(k.org_scope) = 'array' THEN k.org_scope
                     ELSE '[]'::jsonb
                 END
             ) AS elem
        WHERE elem IS NOT NULL AND btrim(elem) <> '' AND elem <> '*'
        ON CONFLICT (org_id) DO NOTHING
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS api_key_orgs (
            key_id BIGINT NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            PRIMARY KEY (key_id, org_id)
        )
        """
    )
    op.execute(
        """
        INSERT INTO api_key_orgs (key_id, org_id)
        SELECT k.id, elem
        FROM api_keys k,
             jsonb_array_elements_text(
                 CASE
                     WHEN jsonb_typeof(k.org_scope) = 'array' THEN k.org_scope
                     ELSE '[]'::jsonb
                 END
             ) AS elem
        WHERE elem IS NOT NULL AND btrim(elem) <> '' AND elem <> '*'
        ON CONFLICT (key_id, org_id) DO NOTHING
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_user_org_grants_org_id'
            ) THEN
                ALTER TABLE user_org_grants
                ADD CONSTRAINT fk_user_org_grants_org_id
                FOREIGN KEY (org_id) REFERENCES organizations(org_id) ON DELETE CASCADE;
            END IF;
        END $$
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_workspace_nodes_org_id'
            ) THEN
                ALTER TABLE workspace_nodes
                ADD CONSTRAINT fk_workspace_nodes_org_id
                FOREIGN KEY (org_id) REFERENCES organizations(org_id) ON DELETE CASCADE;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE workspace_nodes
        DROP CONSTRAINT IF EXISTS fk_workspace_nodes_org_id
        """
    )
    op.execute(
        """
        ALTER TABLE user_org_grants
        DROP CONSTRAINT IF EXISTS fk_user_org_grants_org_id
        """
    )
    op.execute("DROP TABLE IF EXISTS api_key_orgs")
    op.execute("DROP TABLE IF EXISTS organizations")
