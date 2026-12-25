"""Admin operations (BM25 rebuild, OpenAPI schema)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_404, RESPONSE_503
from local_rag.logger import log

router = APIRouter(prefix="/api/admin", tags=["admin"])


class Bm25RebuildRequest(BaseModel):
    org_id: str = Field(..., min_length=1, max_length=48)


@router.get("/openapi.json")
def admin_openapi_json(
    request: Request,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Return OpenAPI schema when /docs is disabled in production."""
    return request.app.openapi()


@router.post("/chroma/provision-org")
def provision_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Create Chroma tenant/database for an org (HTTP/RaaS mode only)."""
    from local_rag.vectorstore.chroma_client import provision_org_chroma

    log.info("Admin Chroma provision org_id=%s", req.org_id)
    provision_org_chroma(req.org_id)
    return {"status": "ok", "org_id": req.org_id}


@router.post("/chroma/provision-workspace")
def provision_workspace_chroma_admin(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Re-provision Chroma tenants/databases for all workspace orgs (after server reset)."""
    from local_rag.vectorstore.chroma_client import ensure_workspace_orgs_chroma

    log.info("Admin Chroma workspace provision started")
    org_ids = ensure_workspace_orgs_chroma()
    log.info("Admin Chroma workspace provision complete orgs=%d", len(org_ids))
    return {"status": "ok", "org_ids": org_ids}


@router.post("/chroma/migrate-org")
def migrate_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Scan legacy vs per-project Chroma collections and report chunk counts (migration tool)."""
    from local_rag.org.chroma_migrate import migrate_org_chroma_report

    return migrate_org_chroma_report(req.org_id)


@router.post("/chroma/purge-org")
def purge_org_chroma_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Delete all Chroma collections for an org (HTTP/RaaS mode only)."""
    from local_rag.vectorstore.chroma_client import purge_org_chroma

    log.info("Admin Chroma purge initiated org_id=%s", req.org_id)
    deleted = purge_org_chroma(req.org_id)
    log.info("Admin Chroma purge complete org_id=%s deleted_collections=%d", req.org_id, deleted)
    return {"status": "ok", "org_id": req.org_id, "deleted_collections": deleted}


@router.post("/bm25/rebuild", responses=RESPONSE_503)
def rebuild_bm25_admin(
    req: Bm25RebuildRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """Rebuild BM25 sidecar for each project collection in the org."""
    from local_rag.index.bm25_store import rebuild_bm25_from_collection, rebuild_bm25_from_dense_store
    from local_rag.index.dense.project_store import open_dense_store_for_project
    from local_rag.org.storage import (
        ensure_project_bm25_dir,
        org_database,
        org_tenant,
        project_collection_name,
        resolve_vector_index_for_project,
    )
    from local_rag.project.loader import load_manifest
    from local_rag.vectorstore.chroma_client import create_chroma_client
    from local_rag.workspace.org import project_ids_for_org

    org_id = req.org_id
    log.info("Admin BM25 rebuild started org_id=%s", org_id)
    chroma_client = None
    rebuilt: list[str] = []
    try:
        for project_id in project_ids_for_org(org_id):
            manifest = load_manifest(project_id)
            index = resolve_vector_index_for_project(
                project_id,
                manifest.index if manifest else None,
            )
            backend = str(index.get("backend", "chroma")).strip().lower() or "chroma"
            coll_name = str(index.get("collection", project_collection_name(project_id)))
            bm25_dir = ensure_project_bm25_dir(org_id, project_id)
            if backend in {"pgvector", "qdrant"}:
                store = open_dense_store_for_project(backend, collection=coll_name, org_id=org_id)
                if store is None:
                    raise RuntimeError(f"Unsupported dense backend: {backend}")
                rebuild_bm25_from_dense_store(store, db_path=bm25_dir, org_id=org_id)
            else:
                if chroma_client is None:
                    chroma_client = create_chroma_client(
                        tenant=org_tenant(org_id),
                        database=org_database(org_id),
                    )
                collection = chroma_client.get_collection(coll_name)
                rebuild_bm25_from_collection(collection, db_path=bm25_dir)
            rebuilt.append(project_id)
    except Exception as exc:
        log.error("Admin BM25 rebuild failed org_id=%s rebuilt_so_far=%s error=%s", org_id, rebuilt, exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail=problem_detail(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                detail="BM25 rebuild failed.",
            ),
        ) from exc
    from local_rag.vectorstore import bump_kb_revision_marker

    bump_kb_revision_marker()
    return {"status": "ok", "org_id": org_id, "rebuilt": rebuilt}


@router.get("/ingest/dlq")
def list_ingest_dlq_admin(
    _: Annotated[None, Depends(require_platform_admin)],
    limit: int = 50,
    org_id: str | None = None,
) -> dict[str, Any]:
    """List ingest jobs moved to the dead-letter queue after max retries."""
    from api.jobs.ingest_queue import list_dlq_entries

    capped = max(1, min(limit, 200))
    return {"items": list_dlq_entries(limit=capped, org_id=org_id)}


@router.post("/ingest/dlq/{job_id}/requeue", responses=RESPONSE_404)
def requeue_ingest_dlq_admin(
    job_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
    org_id: str | None = None,
) -> dict[str, Any]:
    """Remove a job from the DLQ and enqueue it for another attempt."""
    from api.jobs.ingest_queue import requeue_dlq_job

    if not requeue_dlq_job(job_id, org_id=org_id):
        raise HTTPException(
            status_code=404,
            detail=problem_detail(
                code=ErrorCode.NOT_FOUND,
                detail=f"Ingest job {job_id!r} not found in DLQ.",
            ),
        )
    log.info("Admin DLQ job manually requeued job_id=%s", job_id)
    return {"status": "ok", "job_id": job_id}
