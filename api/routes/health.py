"""
api/routes/health.py
--------------------
GET /api/health  — liveness + DB readiness check
GET /api/status  — detailed knowledge base info
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from local_rag import vectorstore
from local_rag.core.app import RAGApp
from api.models import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


def _kernel_health(request: Request) -> dict:
    from local_rag.health import probe_health

    rag_app = getattr(request.app.state, "rag_app", None)
    if isinstance(rag_app, RAGApp):
        return rag_app.health()
    return probe_health(use_active_context=True).to_dict()


@router.get("/health/live", summary="Liveness probe")
async def health_live():
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe")
async def health_ready(request: Request):
    from local_rag import config
    from local_rag.health import chroma_reachable, disk_usage_for_path, model_server_reachable

    kb = vectorstore.status()
    kernel = _kernel_health(request)
    chroma_ok = chroma_reachable()
    model_ok = model_server_reachable()
    disk = disk_usage_for_path(config.active_vector_db_path())
    ready = bool(kb.ready and kernel.get("started") and chroma_ok)
    if model_ok is False:
        ready = False
    return {
        "status": "ok" if ready else "degraded",
        "db_ready": kb.ready,
        "kernel_started": bool(kernel.get("started", False)),
        "chroma_reachable": chroma_ok,
        "model_server_reachable": model_ok,
        "disk": disk,
    }


@router.get("/health", response_model=HealthResponse, summary="Health check")
async def health(request: Request):
    """
    Returns server liveness and vector database readiness.

    Use this as a readiness probe before sending RFP queries.
    """
    kb = vectorstore.status()
    kernel = _kernel_health(request)
    llm_ready = bool(kernel.get("llm", False))
    reranker_ready = bool(kernel.get("reranker", False))
    kernel_started = bool(kernel.get("started", False))
    raw_models = kernel.get("models")
    models = (
        {str(k): bool(v) for k, v in raw_models.items()}
        if isinstance(raw_models, dict)
        else None
    )
    degraded = not kb.ready or not kernel_started
    if not reranker_ready:
        degraded = True
    return HealthResponse(
        status="ok" if not degraded else "degraded",
        db_ready=kb.ready,
        chunk_count=kb.chunk_count,
        embedding_model=kb.embedding_model,
        db_path=kb.db_path,
        llm_ready=llm_ready,
        reranker_ready=reranker_ready,
        models=models,
        kernel_started=kernel_started,
    )


@router.get("/status", summary="Knowledge base details")
async def status(request: Request):
    """
    Returns detailed knowledge base information including
    indexed source documents and configuration.
    """
    kb = vectorstore.status()
    kernel = _kernel_health(request)
    return {
        "ready": kb.ready,
        "chunk_count": kb.chunk_count,
        "source_files": kb.source_files,
        "document_count": len(kb.source_files),
        "embedding_model": kb.embedding_model,
        "db_path": kb.db_path,
        "message": kb.message or "Knowledge base is ready.",
        "kernel": kernel,
        "kernel_started": bool(kernel.get("started", False)),
    }
