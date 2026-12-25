"""Add non-superuser smartd_runtime login role and grant 043/045 table privileges.

Revision ID: 046
Revises: 045
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "046"
down_revision: str | None = "045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES_043_045: tuple[str, ...] = (
    "connector_sources",
    "connector_synced_items",
    "connector_sync_runs",
    "user_passkeys",
    "webauthn_challenges",
)


def upgrade() -> None:
    # 1. Ensure non-superuser runtime login role exists with NOBYPASSRLS and
    # membership ONLY in smartd_app and smartd_admin.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_runtime') THEN
                CREATE ROLE smartd_runtime
                    LOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOREPLICATION
                    NOBYPASSRLS;
            ELSE
                ALTER ROLE smartd_runtime
                    LOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOREPLICATION
                    NOBYPASSRLS;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app') THEN
                GRANT smartd_app TO smartd_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                GRANT smartd_admin TO smartd_runtime;
            END IF;
        END
        $$;
        """
    )

    # 2. Grant DML + sequence privileges on tables introduced in migrations 043 & 045
    # (plus all public schema tables/sequences and default privileges for future migrations).
    tables_sql = ", ".join(f"public.{t}" for t in _TABLES_043_045)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
               AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin;
                GRANT SELECT, INSERT, UPDATE, DELETE ON {tables_sql} TO smartd_app, smartd_admin;
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin;
                ALTER DEFAULT PRIVILEGES IN SCHEMA public
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO smartd_app, smartd_admin;
                ALTER DEFAULT PRIVILEGES IN SCHEMA public
                    GRANT USAGE, SELECT ON SEQUENCES TO smartd_app, smartd_admin;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    tables_sql = ", ".join(f"public.{t}" for t in _TABLES_043_045)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE ON {tables_sql} FROM smartd_app;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_runtime') THEN
                    REVOKE smartd_app FROM smartd_runtime;
                END IF;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE ON {tables_sql} FROM smartd_admin;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_runtime') THEN
                    REVOKE smartd_admin FROM smartd_runtime;
                END IF;
            END IF;
        END
        $$;
        """
    )
