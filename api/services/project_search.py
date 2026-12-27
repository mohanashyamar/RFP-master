"""Project-scoped search (warm registry or cold manifest scope)."""

from __future__ import annotations

from fastapi import HTTPException

from api.models import SearchRequest
from api.services.project_runtime import get_registry
from api.services.retrieval_metadata import retrieval_metadata_payload
from local_rag import config as core_config
from local_rag import vectorstore
from local_rag.project import load_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.retrieval import execute_retrieval
from local_rag.runtime_config.snapshot import RuntimeSnapshot
from local_rag.logger import log
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access


def _search_under_scope(
    manifest: object,
    req: SearchRequest,
    *,
    rag_ctx: object | None = None,
) -> dict:
    from api.services.index_filter_bridge import index_filter_from_request
    from local_rag.org.storage import require_project_org_id, resolve_vector_index_for_project

    project_id = str(getattr(manifest, "project_id", "") or "")
    manifest_index = getattr(manifest, "index", None) if hasattr(manifest, "index") else None
    resolve_vector_index_for_project(project_id, manifest_index)
    org_id = require_project_org_id(project_id)
    where = index_filter_from_request(req, org_id=org_id, project_scope=project_id)
    outcome = execute_retrieval(
        query=req.query,
        max_results=req.max_results,
        where=where,
        query_variants=req.query_variants or None,
        ctx=rag_ctx,
    )
    from local_rag.retrieval.http_audit import audit_retrieval_outcome

    audit_retrieval_outcome(tool="project_search", query=req.query, outcome=outcome)
    display = outcome.results if outcome.status == "ok" else []
    return {
        "query": req.query,
        "status": outcome.status,
        "message": outcome.message,
        "total_found": len(display),
        "results": [
            {
                "document": r.document,
                "source": r.source,
                "doc_type": r.doc_type,
                "page": r.page,
                "score": r.rerank_score,
                "vector_score": float(getattr(r, "vector_score", 0.0) or 0.0),
                "rerank_score": float(getattr(r, "rerank_score", 0.0) or 0.0),
                "chunk_id": str(getattr(r, "chunk_id", "") or ""),
                "project_id": project_id or None,
                "bboxes": list(getattr(r, "bboxes", None) or []),
                "section_heading": str(getattr(r, "section_heading", "") or ""),
            }
            for r in display
        ],
        "metadata": retrieval_metadata_payload(outcome.metadata),
    }


def run_project_search(project_id: str, req: SearchRequest) -> dict:
    """Search a project using warm registry state or cold manifest scope."""
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        log.warning("[security] Project read access denied project_id=%s reason=%s", project_id, exc)
        from api.safe_errors import ACCESS_DENIED_DETAIL

        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    registry = get_registry()
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.org.storage import resolve_project_org_context

    if registry.is_running(project_id):
        entry = registry.get_running(project_id)
        org_id, _node_id = resolve_project_org_context(project_id)
        org_tok = set_active_org_id(org_id) if org_id else None
        try:
            with project_runtime_scope(entry.manifest, entry.snapshot):
                if not vectorstore.is_ready():
                    log.warning("Project vectorstore not ready project_id=%s", project_id)
                    raise HTTPException(
                        status_code=503,
                        detail="Knowledge base is not ready. Add files and run indexing first.",
                    )
                if vectorstore.status().chunk_count == 0:
                    log.warning("Project knowledge base is empty project_id=%s", project_id)
                    return {"query": req.query, "results": [], "total_found": 0, "status": "empty_kb"}
                return _search_under_scope(entry.manifest, req, rag_ctx=entry.rag_ctx)
        finally:
            if org_tok is not None:
                reset_active_org_id(org_tok)
    return run_test_search(project_id, req)


def run_test_search(project_id: str, req: SearchRequest) -> dict:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        log.warning("[security] Project read access denied project_id=%s reason=%s", project_id, exc)
        from api.safe_errors import ACCESS_DENIED_DETAIL

        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    from local_rag.org.runtime import manifest_with_resolved_index
    from local_rag.org.storage import resolve_project_org_context

    from local_rag.org.context import reset_active_org_id, set_active_org_id

    org_id, _node_id = resolve_project_org_context(project_id)
    if org_id:
        manifest = manifest_with_resolved_index(manifest, org_id)
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    org_tok = set_active_org_id(org_id) if org_id else None
    try:
        with project_runtime_scope(manifest, snapshot):
            core_config.reload_runtime_config()
            vectorstore.load()
            if not vectorstore.is_ready():
                log.warning("Project vectorstore not ready project_id=%s", project_id)
                raise HTTPException(
                    status_code=503,
                    detail="Knowledge base is not ready. Add files and run indexing first.",
                )
            if vectorstore.status().chunk_count == 0:
                log.warning("Project knowledge base is empty project_id=%s", project_id)
                return {"query": req.query, "results": [], "total_found": 0, "status": "empty_kb"}
            return _search_under_scope(manifest, req)
    finally:
        if org_tok is not None:
            reset_active_org_id(org_tok)
