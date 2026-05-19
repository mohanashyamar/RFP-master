"""
api/routes/generate.py
-----------------------
POST /api/generate — hybrid search + LLM answer synthesis.
"""

from __future__ import annotations

import json
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from local_rag import llm, vectorstore
from local_rag.formatters import compile_xml_context
from local_rag.logger import log
from local_rag.index.chroma_filters import build_chroma_where
from local_rag.retrieval import execute_retrieval
from api.models import ChunkResult

router = APIRouter(prefix="/api", tags=["generate"])


class GenerateRequest(BaseModel):
    question: str
    max_results: int = Field(default=5, ge=1, le=20)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None


def _retrieval_or_error(req: GenerateRequest):
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Ingest documents via the Knowledge Base tab first.",
        )
    where = build_chroma_where(
        filter_source=req.filter_source,
        filter_doc_type=req.filter_doc_type,
        filter_team=req.filter_team,
        filter_doc_year=req.filter_doc_year,
        filter_corpus_type=req.filter_corpus_type,
        filter_business_unit=req.filter_business_unit,
    )
    return execute_retrieval(query=req.question, max_results=req.max_results, where=where)


def _no_match_payload(req: GenerateRequest, outcome) -> dict:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    return {
        "question": req.question,
        "answer": "Information not found in knowledge base.",
        "sources": sources,
        "results": [],
        "status": outcome.status,
        "message": outcome.message,
        "metadata": {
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
    }


def _results_payload(req: GenerateRequest, outcome, answer: str) -> dict:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    results = [
        ChunkResult(
            document=r.document,
            source=r.source,
            doc_type=r.doc_type,
            page=r.page,
            vector_score=r.vector_score,
            rerank_score=r.rerank_score,
            chunk_id=r.chunk_id,
        ).model_dump()
        for r in ranked
    ]
    return {
        "question": req.question,
        "answer": answer,
        "sources": sources,
        "results": results,
        "status": outcome.status,
        "message": outcome.message,
        "metadata": {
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
    }


@router.post("/generate")
async def generate_answer(req: GenerateRequest):
    log.info(f"GENERATE | question='{req.question[:80]}'")
    t0 = time.perf_counter()
    outcome = _retrieval_or_error(req)
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    log.info(
        f"GENERATE | status={outcome.status} | "
        f"retrieved {len(ranked)} chunk(s) from {len(sources)} source(s): {sources}"
    )
    if outcome.status in {"empty_kb", "no_match", "retrieval_error"}:
        return _no_match_payload(req, outcome)
    context = compile_xml_context(ranked)
    try:
        answer = await llm.generate_async(req.question, context)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        log.error(f"GENERATE | LLM call failed: {exc}")
        raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
    log.info(f"GENERATE done | {time.perf_counter() - t0:.2f}s | {len(answer)} chars")
    return _results_payload(req, outcome, answer)


@router.post("/generate/stream")
async def generate_answer_stream(req: GenerateRequest):
    log.info(f"GENERATE stream | question='{req.question[:80]}'")
    outcome = _retrieval_or_error(req)
    if outcome.status in {"empty_kb", "no_match", "retrieval_error"}:
        payload = _no_match_payload(req, outcome)

        async def err_stream():
            yield f"data: {json.dumps(payload)}\n\n"

        return StreamingResponse(err_stream(), media_type="text/event-stream")
    context = compile_xml_context(outcome.results)

    async def event_stream():
        try:
            answer = await llm.generate_async(req.question, context)
            payload = _results_payload(req, outcome, answer)
            yield f"data: {json.dumps(payload)}\n\n"
        except Exception as exc:
            err = {"error": str(exc)}
            yield f"data: {json.dumps(err)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
