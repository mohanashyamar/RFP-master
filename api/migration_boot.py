"""Apply Alembic before application imports that read Postgres."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_MIGRATION_LOCK_KEY = 87201401


def _management_dsn() -> str:
    return (
        os.getenv("DATABASE_URL_ADMIN", "").strip()
        or os.getenv("DATABASE_MIGRATION_URL", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
    )


def _vector_dsn() -> str:
    return os.getenv("PGVECTOR_DSN", "").strip() or os.getenv("DATABASE_URL", "").strip()


def _same_database(conn: object, dsn: str) -> bool:
    import psycopg

    identity = conn.execute(
        "SELECT current_database(), COALESCE(inet_server_addr()::text, ''), COALESCE(inet_server_port(), 0)"
    ).fetchone()
    with psycopg.connect(dsn) as other:
        other_identity = other.execute(
            "SELECT current_database(), COALESCE(inet_server_addr()::text, ''), COALESCE(inet_server_port(), 0)"
        ).fetchone()
    return identity == other_identity


def _upgrade(root: Path, ini_name: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(root / ini_name), "upgrade", "head"],
        cwd=root,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Database migration failed for {ini_name}.")


def migrate_before_import(root: Path) -> None:
    """Upgrade management and vector schemas. Fail closed if Alembic cannot run."""
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        return
    if not os.getenv("DATABASE_URL", "").strip():
        return
    if os.getenv("ALEMBIC_SKIP", "").strip().lower() in {"1", "true", "yes"}:
        return
    management = _management_dsn()
    if not management:
        raise RuntimeError("DATABASE_URL is required to lock database migrations.")
    import psycopg

    with psycopg.connect(management) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_KEY,))
        try:
            _upgrade(root, "alembic.ini")
            vector = _vector_dsn()
            if vector and not _same_database(conn, vector):
                with psycopg.connect(vector) as vector_conn:
                    vector_conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_KEY,))
                    try:
                        _upgrade(root, "alembic_vector.ini")
                    finally:
                        vector_conn.execute(
                            "SELECT pg_advisory_unlock(%s)",
                            (_MIGRATION_LOCK_KEY,),
                        )
            else:
                _upgrade(root, "alembic_vector.ini")
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_KEY,))
