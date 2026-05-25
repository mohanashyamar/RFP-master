"""Project-scoped test search."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag import config as core_config
from local_rag import vectorstore
from local_rag.project import load_manifest
from local_rag.retrieval import execute_retrieval
from local_rag.runtime_config.state import request_manifest_context
from api.models import SearchRequest


def run_test_search(project_id: str, req: SearchRequest) -> dict:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    with request_manifest_context(manifest):
        core_config.reload_runtime_config()
        vectorstore.load()
        if not vectorstore.is_ready():
            raise HTTPException(
                status_code=503,
                detail="Knowledge base is not ready. Add files and run indexing first.",
            )
        if vectorstore.status().chunk_count == 0:
            return {"query": req.query, "results": [], "total_found": 0}
        from local_rag.index.chroma_filters import build_chroma_where

        where = build_chroma_where(
            filter_source=req.filter_source,
            filter_doc_type=req.filter_doc_type,
            filter_team=req.filter_team,
            filter_doc_year=req.filter_doc_year,
            filter_corpus_type=req.filter_corpus_type,
            filter_business_unit=req.filter_business_unit,
        )
        outcome = execute_retrieval(
            query=req.query,
            max_results=req.max_results,
            where=where,
        )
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
                }
                for r in display
            ],
        }
