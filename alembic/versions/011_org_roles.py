"""Add org role columns to user_org_grants and api_key_orgs.

Revision ID: 011
Revises: 010
Create Date: 2026-06-10

"""

from typing import Sequence, Union

from alembic import op

revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE user_org_grants
        ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member'
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'chk_user_org_grants_role'
            ) THEN
                ALTER TABLE user_org_grants
                ADD CONSTRAINT chk_user_org_grants_role
                CHECK (role IN ('member', 'org_admin'));
            END IF;
        END $$
        """
    )
    op.execute(
        """
        ALTER TABLE api_key_orgs
        ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member'
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'chk_api_key_orgs_role'
            ) THEN
                ALTER TABLE api_key_orgs
                ADD CONSTRAINT chk_api_key_orgs_role
                CHECK (role IN ('member', 'readonly'));
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE api_key_orgs DROP CONSTRAINT IF EXISTS chk_api_key_orgs_role")
    op.execute("ALTER TABLE api_key_orgs DROP COLUMN IF EXISTS role")
    op.execute("ALTER TABLE user_org_grants DROP CONSTRAINT IF EXISTS chk_user_org_grants_role")
    op.execute("ALTER TABLE user_org_grants DROP COLUMN IF EXISTS role")
