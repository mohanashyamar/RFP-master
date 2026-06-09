"""
api/routes/health.py
--------------------
GET /api/health/live  — T0 liveness probe (always 200)
GET /api/health/ready — T1 readiness probe (boolean flags only)
GET /api/health       — T2 operational health (authenticated)
GET /api/status       — T2 operational status (authenticated)
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from local_rag.core.app import RAGApp
from api.models import HealthResponse, StatusResponse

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
    from local_rag.health import chroma_reachable, model_server_reachable
    from local_rag.index.runtime_status import (
        active_vector_store_status,
        requires_chroma_connectivity,
    )

    kb = active_vector_store_status()
    kernel = _kernel_health(request)
    chroma_ok = chroma_reachable() if requires_chroma_connectivity() else True
    model_ok = model_server_reachable()
    ready = bool(kb.ready and kernel.get("started") and chroma_ok)
    if model_ok is False:
        ready = False
    return {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        "db_ready": kb.ready,
        "kernel_started": bool(kernel.get("started", False)),
        "chroma_reachable": chroma_ok,
        "model_server_reachable": model_ok,
        "index_backend": kb.db_path if kb.ready else None,
    }


@router.get("/health", summary="Health check")
async def health(request: Request) -> HealthResponse:
    from local_rag.index.runtime_status import active_vector_store_status

    kb = active_vector_store_status()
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
        llm_ready=llm_ready,
        reranker_ready=reranker_ready,
        models=models,
        kernel_started=kernel_started,
    )


@router.get("/status", summary="Knowledge base status")
async def status(request: Request) -> StatusResponse:
    from local_rag.index.runtime_status import active_vector_store_status

    kb = active_vector_store_status()
    kernel = _kernel_health(request)
    return StatusResponse(
        ready=kb.ready,
        chunk_count=kb.chunk_count,
        document_count=len(kb.source_files),
        embedding_model=kb.embedding_model,
        message=kb.message or "Knowledge base is ready.",
        kernel_started=bool(kernel.get("started", False)),
        kernel_status=str(kernel.get("status", "unknown")),
    )
