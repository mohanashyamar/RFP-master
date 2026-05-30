"""Admin operations (BM25 rebuild, OpenAPI schema)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _require_admin() -> None:
    from local_rag.security.api_key_registry import get_request_api_key_scope

    scope = get_request_api_key_scope()
    if scope is None or "*" not in scope:
        raise HTTPException(status_code=403, detail="Admin API key required.")


class Bm25RebuildRequest(BaseModel):
    org_id: str = Field(..., min_length=1, max_length=48)


@router.get("/openapi.json")
def admin_openapi_json(
    request: Request,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Return OpenAPI schema when /docs is disabled in production."""
    return request.app.openapi()


@router.post("/bm25/rebuild")
def rebuild_bm25_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Rebuild BM25 sidecar from the org Chroma collection."""
    from local_rag.index.bm25_store import rebuild_bm25_from_collection
    from local_rag.org.storage import org_collection_name, org_vector_db_path
    from local_rag.vectorstore.chroma_client import create_chroma_client

    db_path = org_vector_db_path(org_id)
    if not db_path.is_dir():
        raise HTTPException(status_code=404, detail=f"No vector store for org: {req.org_id}")
    try:
        client = create_chroma_client(path=str(db_path))
        collection = client.get_collection(org_collection_name(req.org_id))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    rebuild_bm25_from_collection(collection, db_path=db_path)
    from local_rag.vectorstore import bump_kb_revision_marker

    bump_kb_revision_marker()
    return {"status": "ok", "org_id": req.org_id, "db_path": str(db_path)}
