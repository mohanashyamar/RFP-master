"""
api/routes/health.py
--------------------
GET /api/health/live  — T0 liveness probe (always 200, dependency-free)
GET /api/health/ready — T1 readiness probe (200 when ready, 503 when degraded)
GET /api/health       — T2 operational health (authenticated)
GET /api/status       — T2 operational status (authenticated)
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from api.models import HealthResponse, StatusResponse
from local_rag.core.app import RAGApp

router = APIRouter(prefix="/api", tags=["health"])

_PROBE_TIMEOUT_SECONDS = 2.0


def _kernel_health(request: Request) -> dict:
    from local_rag.health import probe_health

    rag_app = getattr(request.app.state, "rag_app", None)
    if isinstance(rag_app, RAGApp):
        return rag_app.health()
    return probe_health(use_active_context=True).to_dict()


def _component_state(value: bool | None) -> str:
    if value is None:
        return "not_configured"
    return "ok" if value else "degraded"


@router.get("/health/live", summary="Liveness probe")
async def health_live():
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe")
async def health_ready(request: Request) -> JSONResponse:
    from local_rag.health import (
        chroma_reachable,
        model_server_reachable,
        pgvector_reachable,
        postgres_reachable,
        redis_reachable,
    )
    from local_rag.index.runtime_status import (
        active_vector_store_status,
        requires_chroma_connectivity,
    )

    kb = active_vector_store_status()
    kernel = _kernel_health(request)
    need_chroma = requires_chroma_connectivity()

    chroma_ok, model_ok, postgres_ok, pgvector_ok, redis_ok = await asyncio.gather(
        asyncio.to_thread(chroma_reachable) if need_chroma else asyncio.sleep(0, result=True),
        asyncio.to_thread(model_server_reachable),
        asyncio.to_thread(postgres_reachable, _PROBE_TIMEOUT_SECONDS),
        asyncio.to_thread(pgvector_reachable, _PROBE_TIMEOUT_SECONDS),
        asyncio.to_thread(redis_reachable, _PROBE_TIMEOUT_SECONDS),
    )

    ready = bool(kb.ready and kernel.get("started") and chroma_ok)
    if model_ok is False:
        ready = False
    if postgres_ok is False:
        ready = False
    if pgvector_ok is False:
        ready = False
    if redis_ok is False:
        ready = False

    payload = {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        "db_ready": kb.ready,
        "kernel_started": bool(kernel.get("started", False)),
        "chroma_reachable": chroma_ok,
        "model_server_reachable": model_ok,
        "postgres_reachable": postgres_ok,
        "pgvector_reachable": pgvector_ok,
        "redis_reachable": redis_ok,
        "index_backend": kb.db_path if kb.ready else None,
        "components": {
            "vector_store": _component_state(bool(kb.ready)),
            "kernel": _component_state(bool(kernel.get("started", False))),
            "postgres": _component_state(postgres_ok),
            "pgvector": _component_state(pgvector_ok),
            "redis": _component_state(redis_ok),
            "chroma": _component_state(bool(chroma_ok)),
            "model_server": _component_state(model_ok),
        },
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)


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
