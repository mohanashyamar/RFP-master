"""
Shared vector database operations for MCP and FastAPI.

Public API is stable; implementation is split across revision, chroma_binding,
cache, and search submodules.
"""

from __future__ import annotations

import chromadb

from local_rag.index.types import KBStatus, SearchResult
from local_rag.runtime_config.access import active_rag_config
from local_rag.vectorstore.cache import (
    _MANAGER_CACHE_MAX,
    _manager_cache,
    _manager_cache_lock,
    _snapshot_cache_key,
    db,
    get_db,
)
from local_rag.vectorstore.chroma_binding import VectorStoreManager
from local_rag.vectorstore.revision import (
    KB_REVISION_MARKER,
    _last_synced_kb_revision,
    bump_kb_revision_marker,
    read_kb_revision_marker,
    sync_vectorstore_if_kb_rebuilt_externally,
)
from local_rag.vectorstore.search import (
    expand_query_for_search,
    hybrid_search,
    is_ready,
    load,
    make_query_variants,
    search,
    search_with_diagnostics,
    status,
)

__all__ = [
    "KB_REVISION_MARKER",
    "VectorStoreManager",
    "SearchResult",
    "KBStatus",
    "bump_kb_revision_marker",
    "read_kb_revision_marker",
    "sync_vectorstore_if_kb_rebuilt_externally",
    "get_db",
    "db",
    "is_ready",
    "load",
    "status",
    "expand_query_for_search",
    "make_query_variants",
    "search",
    "search_with_diagnostics",
    "hybrid_search",
    "bm25_index_loaded",
    "peek_kb_disk_summary",
]


def bm25_index_loaded() -> bool:
    """True when a non-empty BM25 sidecar is loaded for the active vector DB."""
    if not is_ready():
        return False
    from local_rag.index.runtime_status import active_backend_name

    if active_backend_name() != "chroma":
        from local_rag.index.bm25_sidecar import get_bm25_sidecar

        return get_bm25_sidecar().is_ready()
    store = get_db()
    payload = getattr(store, "_bm25_payload", None)
    if not payload:
        return False
    return bool(payload.get("ids"))


def peek_kb_disk_summary() -> KBStatus:
    """
    Read persisted chunk count from the active backend without loading models.
    """
    from local_rag.index.runtime_status import active_backend_name, active_vector_store_status

    if active_backend_name() != "chroma":
        return active_vector_store_status()
    try:
        cfg = active_rag_config()
        from local_rag.vectorstore.chroma_client import open_chroma_for_index

        client = open_chroma_for_index(
            tenant=cfg.active_tenant(),
            database=cfg.active_database(),
        )
        coll = client.get_collection(name=cfg.active_collection_name())
        count = int(coll.count())
        db_path = cfg.active_vector_db_path()
        bm25_path = db_path / "bm25_index.pkl"
        hint = (
            "Embedding/rerank models still loading — semantic search will work once startup completes. "
            "Chunk count below is read directly from the Chroma server."
        )
        if not bm25_path.exists():
            hint += " No bm25_index.pkl yet — run ingest for BM25 hybrid retrieval."
        return KBStatus(
            ready=False,
            chunk_count=count,
            source_files=[],
            embedding_model=cfg.models.embedding_model,
            db_path=str(db_path),
            collection_name=cfg.active_collection_name(),
            message=hint,
        )
    except Exception as err:
        fallback_cfg = active_rag_config()
        fallback_path = fallback_cfg.active_vector_db_path()
        return KBStatus(
            ready=False,
            chunk_count=0,
            source_files=[],
            embedding_model=fallback_cfg.models.embedding_model,
            db_path=str(fallback_path),
            collection_name=fallback_cfg.active_collection_name(),
            message=f"Disk peek failed ({err}). Collection may not exist until first ingest.",
        )
