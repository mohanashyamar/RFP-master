"""
api/routes/search.py
--------------------
POST /api/search — hybrid search + single-stage reranking

Returns ranked chunks from the knowledge base.
The caller (web UI, LLM agent, or any HTTP client) handles
answer synthesis with their own LLM of choice.
"""

from local_rag.logger import log, log_context
from fastapi import APIRouter, HTTPException
from local_rag import vectorstore
from local_rag.retrieval import execute_retrieval
from api.models import SearchRequest, SearchResponse, ChunkResult
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


# API Route
router = APIRouter(prefix="/api", tags=["search"])


@router.post("/search", response_model=SearchResponse, summary="Search knowledge base", responses=RESPONSE_503)
async def search(req: SearchRequest):
    """
    Search the local RFP knowledge base using hybrid retrieval
    and reranking.

    **Pipeline:**
    1. Query variants (`QUERY_VARIANT_MODE`: minimal vs full templates)
    2. Dense Chroma search + sparse BM25 per variant; weighted RRF merge; dedupe; cap to `max_results × RERANK_POOL_MULTIPLIER`
    3. Rerank every candidate in that pool (local `CrossEncoder` or deprecated generative backend)
    4. Return top `max_results` by `rerank_score` (subject to `RETRIEVAL_CONFIDENCE_THRESHOLD` and optional rescue in `core/retrieval.py`)

    **Designed for LLM tool use:** pass the returned `document` fields
    as context to any LLM (cloud or local) to synthesize an answer.
    """
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail=(
                "Knowledge base is not ready. Index documents in the product UI "
                "(Libraries → Operate) or use the bench playground at /api/bench."
            ),
        )

    # Check if collection has any documents
    if vectorstore.status().chunk_count == 0:
        return SearchResponse(
            query=req.query,
            status="empty_kb",
            message="Knowledge base is empty. Run ingest first.",
            results=[],
            total_found=0,
        )

    from local_rag.index.chroma_filters import build_chroma_where

    filter_info = ""
    if req.filter_source:
        filter_info += f" | source={req.filter_source}"
    if req.filter_doc_type:
        filter_info += f" | type={req.filter_doc_type}"
    if req.filter_team:
        filter_info += f" | team={req.filter_team}"
    if req.filter_doc_year:
        filter_info += f" | doc_year={req.filter_doc_year}"
    with log_context(phase="search"):
        log.info(
            "Search: q=%d chars, max_results=%d%s",
            len(req.query),
            req.max_results,
            filter_info,
        )
        where = build_chroma_where(
            filter_source=req.filter_source,
            filter_doc_type=req.filter_doc_type,
            filter_team=req.filter_team,
            filter_doc_year=req.filter_doc_year,
            filter_corpus_type=req.filter_corpus_type,
            filter_business_unit=req.filter_business_unit,
        )
        try:
            outcome = execute_retrieval(
                query=req.query,
                max_results=req.max_results,
                where=where,
                query_variants=req.query_variants or None,
            )
        except Exception:
            log.exception("Search failed (q=%d chars)", len(req.query))
            raise
        top_score = outcome.metadata.top_score
        log.info(
            "Search: returned %d chunks (top score=%.3f, status=%s)",
            len(outcome.results),
            top_score if top_score is not None else 0.0,
            outcome.status,
        )
        display_results = outcome.results if outcome.status == "ok" else []
        debug_results = outcome.results if outcome.status != "ok" else []
        chunks = [
            ChunkResult(
                document=r.document,
                source=r.source,
                doc_type=r.doc_type,
                page=r.page,
                vector_score=r.vector_score,
                rerank_score=r.rerank_score,
                chunk_id=r.chunk_id,
            )
            for r in display_results
        ]
        debug_chunks = [
            ChunkResult(
                document=r.document,
                source=r.source,
                doc_type=r.doc_type,
                page=r.page,
                vector_score=r.vector_score,
                rerank_score=r.rerank_score,
                chunk_id=r.chunk_id,
            )
            for r in debug_results
        ]
        return SearchResponse(
            query=req.query,
            status=outcome.status,
            message=outcome.message,
            results=chunks,
            total_found=len(chunks),
            metadata={
                "variant_count": outcome.metadata.variant_count,
                "variant_failures": outcome.metadata.variant_failures,
                "candidate_count": outcome.metadata.candidate_count,
                "rerank_count": outcome.metadata.rerank_count,
                "source_count": outcome.metadata.source_count,
                "retrieval_ms": outcome.metadata.retrieval_ms,
                "rerank_ms": outcome.metadata.rerank_ms,
                "total_ms": outcome.metadata.total_ms,
                "top_score": outcome.metadata.top_score,
                "used_rescue": outcome.metadata.used_rescue,
            },
            debug_results=[c.model_dump() for c in debug_chunks],
        )
