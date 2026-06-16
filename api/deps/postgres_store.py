"""FastAPI dependencies for Postgres-backed org configuration routes."""

from __future__ import annotations

from fastapi import HTTPException


def require_org_postgres_store() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for this endpoint.",
        )
