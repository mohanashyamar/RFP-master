"""API key lifecycle and audit log.

Revision ID: 005
Revises: 004
Create Date: 2026-06-08

"""

from typing import Sequence, Union

from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE api_keys
        ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS rotation_grace_until TIMESTAMPTZ
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS api_key_audit_log (
            id BIGSERIAL PRIMARY KEY,
            key_id BIGINT REFERENCES api_keys(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            actor_user_id UUID,
            actor_ip TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS api_key_audit_log")
    op.execute(
        """
        ALTER TABLE api_keys
        DROP COLUMN IF EXISTS rotation_grace_until,
        DROP COLUMN IF EXISTS revoked_at,
        DROP COLUMN IF EXISTS last_used_at,
        DROP COLUMN IF EXISTS expires_at
        """
    )
