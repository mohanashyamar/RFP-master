"""
api/routes/environment.py
-------------------------
Optional capability probe — soft warnings only, never blocks enterprise stacks.
"""

from __future__ import annotations

import os
import platform

from fastapi import APIRouter

from local_rag.index.vector_engine import resolve_active_vector_backend
from local_rag.runtime.chroma_status import chroma_deployment_info

router = APIRouter(prefix="/api/environment", tags=["environment"])


def _estimate_ram_gb() -> float | None:
    try:
        import psutil
        return round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except ImportError:
        return None


def _manager_cache_max() -> int:
    raw = os.getenv("LOCAL_RAG_MANAGER_CACHE_MAX", "3").strip()
    if not raw.isdigit():
        return 3
    return max(1, min(int(raw), 64))


def _pgvector_capabilities() -> dict:
    from local_rag.db.pgvector_pool import is_pgvector_dsn_configured

    configured = is_pgvector_dsn_configured()
    reachable = False
    migration_run = False
    hnsw_indexes_registered = 0
    collections_missing_hnsw: list[dict] = []
    if configured:
        try:
            from local_rag.index.engines.pgvector_engine import PgVectorEngine

            engine = PgVectorEngine()
            reachable = engine.is_ready()
            if reachable:
                table = os.getenv("PGVECTOR_TABLE", "kb_chunks").strip() or "kb_chunks"
                from local_rag.db.pgvector_pool import get_pgvector_connection
                from local_rag.index.dense.pgvector_hnsw import (
                    list_hnsw_status,
                    list_slices_missing_hnsw,
                )

                with get_pgvector_connection(bypass_rls=True) as conn:
                    ready_rows = list_hnsw_status(conn, limit=500)
                    hnsw_indexes_registered = len(ready_rows)
                    collections_missing_hnsw = list_slices_missing_hnsw(
                        conn,
                        table=table,
                        limit=10,
                    )
                migration_run = reachable
        except Exception:
            reachable = False
    return {
        "configured": configured,
        "reachable": reachable,
        "dsn_set": configured,
        "migration_run": migration_run,
        "hnsw_indexes_registered": hnsw_indexes_registered,
        "collections_missing_hnsw": collections_missing_hnsw,
        "hnsw_index": hnsw_indexes_registered > 0,
    }


def _qdrant_capabilities() -> dict:
    url = os.getenv("QDRANT_URL", "").strip()
    configured = bool(url)
    reachable = False
    if configured:
        try:
            from local_rag.index.engines.qdrant_engine import QdrantEngine

            reachable = QdrantEngine(url=url).is_ready()
        except Exception:
            reachable = False
    return {
        "configured": configured,
        "reachable": reachable,
        "url_set": configured,
    }


@router.get("/capabilities")
async def get_capabilities() -> dict:
    ram_gb = _estimate_ram_gb()
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    llm_configured = bool(provider) and (
        provider == "ollama" or bool(os.getenv("LLM_API_KEY", "").strip())
    )
    return {
        "platform": platform.system(),
        "ram_gb": ram_gb,
        "warnings": [],
        "blocks_any_stack": False,
        "llm_configured": llm_configured,
        "manager_cache_max": _manager_cache_max(),
        "chroma": chroma_deployment_info(),
        "pgvector": _pgvector_capabilities(),
        "qdrant": _qdrant_capabilities(),
        "active_backend": resolve_active_vector_backend(None),
    }
