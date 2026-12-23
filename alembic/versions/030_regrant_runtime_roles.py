"""Re-grant runtime roles on tables created after the RLS revision.

Revision ID: 030
Revises: 029
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision: str = "030"
down_revision: str | None = "029"
branch_labels: str | None = None
depends_on: str | None = None

_GRANT_SQL = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
        RAISE EXCEPTION 'runtime roles smartd_app and smartd_admin are required';
    END IF;
    GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO smartd_app, smartd_admin;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
        GRANT USAGE, SELECT ON SEQUENCES TO smartd_app, smartd_admin;
END $$
"""


def upgrade() -> None:
    op.execute(_GRANT_SQL)


def downgrade() -> None:
    # Grants stay in place. Revoking them would break a running deployment.
    return
