"""Drop api_keys.org_scope; scope lives in api_key_orgs + org_scope_wildcard.

Revision ID: 009
Revises: 008
Create Date: 2026-06-09

"""

from typing import Sequence, Union

from alembic import op

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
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
        ALTER TABLE api_keys
        ADD COLUMN IF NOT EXISTS org_scope_wildcard BOOLEAN NOT NULL DEFAULT false
        """
    )
    op.execute(
        """
        UPDATE api_keys
        SET org_scope_wildcard = true
        WHERE org_scope = '"*"'::jsonb
           OR org_scope = '["*"]'::jsonb
        """
    )
    op.execute(
        """
        ALTER TABLE api_key_audit_log
        ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES organizations(org_id) ON DELETE SET NULL
        """
    )
    op.execute("ALTER TABLE api_keys DROP COLUMN IF EXISTS org_scope")


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE api_keys
        ADD COLUMN IF NOT EXISTS org_scope JSONB NOT NULL DEFAULT '[]'::jsonb
        """
    )
    op.execute(
        """
        UPDATE api_keys k
        SET org_scope = CASE
            WHEN k.org_scope_wildcard THEN '"*"'::jsonb
            ELSE COALESCE(
                (
                    SELECT jsonb_agg(ako.org_id ORDER BY ako.org_id)
                    FROM api_key_orgs ako
                    WHERE ako.key_id = k.id
                ),
                '[]'::jsonb
            )
        END
        """
    )
    op.execute("ALTER TABLE api_keys DROP COLUMN IF EXISTS org_scope_wildcard")
    op.execute("ALTER TABLE api_key_audit_log DROP COLUMN IF EXISTS org_id")
