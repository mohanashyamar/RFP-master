"""Create runtime roles on a dedicated pgvector database and grant table access.

Revision ID: 008
Revises: 007
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "008"
down_revision: str | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app') THEN
                CREATE ROLE smartd_app NOLOGIN NOINHERIT;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                CREATE ROLE smartd_admin NOLOGIN NOINHERIT BYPASSRLS;
            END IF;
            EXECUTE format('GRANT smartd_app TO %I', current_user);
            EXECUTE format('GRANT smartd_admin TO %I', current_user);
        END $$
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    op.execute(
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO smartd_app, smartd_admin
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO smartd_app, smartd_admin
        """
    )


def downgrade() -> None:
    return
