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
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access


def _search_under_scope(
    manifest: object,
    req: SearchRequest,
    *,
    rag_ctx: object | None = None,
) -> dict:
    from local_rag.index.chroma_filters import build_chroma_where
    from local_rag.org.storage import resolve_vector_index_for_project

    project_id = str(getattr(manifest, "project_id", "") or "")
    index = resolve_vector_index_for_project(
        project_id,
        getattr(manifest, "index", None) if hasattr(manifest, "index") else None,
    )
    uses_org_store = "_workspace/orgs/" in str(index.get("path", ""))
    where = build_chroma_where(
        filter_source=req.filter_source,
        filter_doc_type=req.filter_doc_type,
        filter_team=req.filter_team,
        filter_doc_year=req.filter_doc_year,
        filter_corpus_type=req.filter_corpus_type,
        filter_business_unit=req.filter_business_unit,
        filter_sheet_name=req.filter_sheet_name,
        filter_chunk_kind=req.filter_chunk_kind,
        filter_group_label=req.filter_group_label,
        filter_absent_in=req.filter_absent_in,
        filter_period=req.filter_period,
        project_id=project_id if uses_org_store and project_id else None,
    )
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
                "score": r.rerank_score,
                "project_id": project_id or None,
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
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    registry = get_registry()
    if registry.is_running(project_id):
        entry = registry.get_running(project_id)
        with project_runtime_scope(entry.manifest, entry.snapshot):
            if not vectorstore.is_ready():
                raise HTTPException(
                    status_code=503,
                    detail="Knowledge base is not ready. Add files and run indexing first.",
                )
            if vectorstore.status().chunk_count == 0:
                return {"query": req.query, "results": [], "total_found": 0, "status": "empty_kb"}
            return _search_under_scope(entry.manifest, req, rag_ctx=entry.rag_ctx)
    return run_test_search(project_id, req)


def run_test_search(project_id: str, req: SearchRequest) -> dict:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    with project_runtime_scope(manifest, snapshot):
        core_config.reload_runtime_config()
        vectorstore.load()
        if not vectorstore.is_ready():
            raise HTTPException(
                status_code=503,
                detail="Knowledge base is not ready. Add files and run indexing first.",
            )
        if vectorstore.status().chunk_count == 0:
            return {"query": req.query, "results": [], "total_found": 0}
        return _search_under_scope(manifest, req)
