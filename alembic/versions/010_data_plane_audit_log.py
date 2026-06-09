"""Data-plane audit log for search, ingest, delete, login, logout.

Revision ID: 010
Revises: 009
Create Date: 2026-06-09

"""

from typing import Sequence, Union

from alembic import op

revision: str = "010"
down_revision: Union[str, None] = "009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO organizations (org_id, display_name)
        VALUES ('platform', 'Platform')
        ON CONFLICT (org_id) DO NOTHING
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS data_audit_log (
            id BIGSERIAL PRIMARY KEY,
            event_time TIMESTAMPTZ NOT NULL DEFAULT now(),
            org_id TEXT NOT NULL REFERENCES organizations(org_id),
            user_id UUID REFERENCES users(id),
            api_key_id BIGINT REFERENCES api_keys(id) ON DELETE SET NULL,
            actor_ip INET,
            action TEXT NOT NULL,
            resource_type TEXT,
            resource_id TEXT,
            metadata JSONB NOT NULL DEFAULT '{}'
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS data_audit_log_org_time_idx
        ON data_audit_log (org_id, event_time DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS data_audit_log_user_time_idx
        ON data_audit_log (user_id, event_time DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS data_audit_log_user_time_idx")
    op.execute("DROP INDEX IF EXISTS data_audit_log_org_time_idx")
    op.execute("DROP TABLE IF EXISTS data_audit_log")
