"""Admin API key CRUD (Postgres-backed when PROJECT_STORE=postgres)."""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/admin/keys", tags=["admin"])


class ApiKeyCreateRequest(BaseModel):
    key_secret: str = Field(..., min_length=8)
    org_scope: list[str] | str = Field(default_factory=list)
    label: str | None = None


def _require_admin() -> None:
    from local_rag.security.api_key_registry import get_request_api_key_scope

    scope = get_request_api_key_scope()
    if scope is None or "*" not in scope:
        raise HTTPException(status_code=403, detail="Admin API key required.")


@router.get("")
def list_api_keys(_: Annotated[None, Depends(_require_admin)]) -> dict[str, Any]:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        from local_rag.security.api_key_registry import load_scoped_api_keys

        keys = load_scoped_api_keys()
        return {"keys": [{"org_scope": sorted(scope)} for scope in keys.values()]}
    from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(status_code=503, detail="DATABASE_URL not configured.")
    with get_postgres_connection() as conn:
        from local_rag.db.postgres import ensure_schema

        ensure_schema(conn)
        rows = conn.execute(
            "SELECT id, org_scope, label, created_at FROM api_keys ORDER BY created_at DESC"
        ).fetchall()
    return {
        "keys": [
            {
                "id": row[0],
                "org_scope": row[1],
                "label": row[2],
                "created_at": row[3].isoformat() if row[3] else None,
            }
            for row in rows
        ]
    }


@router.post("")
def create_api_key(
    req: ApiKeyCreateRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, str]:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(status_code=501, detail="Set PROJECT_STORE=postgres for DB-backed keys.")
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import insert_api_key

    insert_api_key(req.key_secret, req.org_scope, label=req.label)
    invalidate_api_key_cache()
    return {"status": "ok"}


@router.delete("/{key_secret}")
def delete_api_key(
    key_secret: str,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, str]:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(status_code=501, detail="Set PROJECT_STORE=postgres for DB-backed keys.")
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import delete_api_key_by_secret

    if not delete_api_key_by_secret(key_secret):
        raise HTTPException(status_code=404, detail="API key not found.")
    invalidate_api_key_cache()
    return {"status": "deleted"}
