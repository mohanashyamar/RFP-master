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


@router.post("/chroma/provision-org")
def provision_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Create Chroma tenant/database for an org (HTTP/RaaS mode only)."""
    from local_rag.vectorstore.chroma_client import provision_org_chroma

    provision_org_chroma(req.org_id)
    return {"status": "ok", "org_id": req.org_id}


@router.post("/chroma/provision-workspace")
def provision_workspace_chroma_admin(
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Re-provision Chroma tenants/databases for all workspace orgs (after server reset)."""
    from local_rag.vectorstore.chroma_client import ensure_workspace_orgs_chroma

    org_ids = ensure_workspace_orgs_chroma()
    return {"status": "ok", "org_ids": org_ids}


@router.post("/chroma/migrate-org")
def migrate_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Scan legacy vs per-project Chroma collections and report chunk counts (migration tool)."""
    from local_rag.org.chroma_migrate import migrate_org_chroma_report

    return migrate_org_chroma_report(req.org_id)


@router.post("/chroma/purge-org")
def purge_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Delete all Chroma collections for an org (HTTP/RaaS mode only)."""
    from local_rag.vectorstore.chroma_client import purge_org_chroma

    deleted = purge_org_chroma(req.org_id)
    return {"status": "ok", "org_id": req.org_id, "deleted_collections": deleted}


@router.post("/bm25/rebuild")
def rebuild_bm25_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(_require_admin)],
) -> dict[str, Any]:
    """Rebuild BM25 sidecar for each project collection in the org."""
    from local_rag.index.bm25_store import rebuild_bm25_from_collection
    from local_rag.org.storage import (
        ensure_project_bm25_dir,
        org_database,
        org_tenant,
        org_vector_db_path,
        project_collection_name,
        resolve_vector_index_for_project,
    )
    from local_rag.project.loader import load_manifest
    from local_rag.vectorstore.chroma_client import create_chroma_client
    from local_rag.workspace.org import project_ids_for_org

    org_id = req.org_id
    db_path = org_vector_db_path(org_id)
    if not db_path.is_dir():
        raise HTTPException(status_code=404, detail=f"No vector store for org: {org_id}")
    client = create_chroma_client(
        path=str(db_path),
        tenant=org_tenant(org_id),
        database=org_database(org_id),
    )
    rebuilt: list[str] = []
    try:
        for project_id in project_ids_for_org(org_id):
            manifest = load_manifest(project_id)
            index = resolve_vector_index_for_project(
                project_id,
                manifest.index if manifest else None,
            )
            coll_name = str(index.get("collection", project_collection_name(project_id)))
            collection = client.get_collection(coll_name)
            bm25_dir = ensure_project_bm25_dir(org_id, project_id)
            rebuild_bm25_from_collection(collection, db_path=bm25_dir)
            rebuilt.append(project_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    from local_rag.vectorstore import bump_kb_revision_marker

    bump_kb_revision_marker()
    return {"status": "ok", "org_id": org_id, "db_path": str(db_path), "rebuilt": rebuilt}
