"""Index backend factory — manifest-driven vector store selection."""

from __future__ import annotations

from typing import Any

from local_rag.index.backend import ChromaBm25Backend, IndexBackend
from local_rag.index.backends_extra import PgVectorBm25Backend, QdrantBm25Backend
from local_rag.index.vector_engine import _VALID_BACKENDS, resolve_active_vector_backend

_BACKENDS: dict[str, type] = {
    "chroma": ChromaBm25Backend,
    "pgvector": PgVectorBm25Backend,
    "qdrant": QdrantBm25Backend,
}


class QdrantBackend:
    """Backward-compatible alias for ``QdrantBm25Backend``."""

    def load(self) -> bool:
        return QdrantBm25Backend().load()

    def is_ready(self) -> bool:
        return QdrantBm25Backend().is_ready()

    def status(self):
        return QdrantBm25Backend().status()

    def hybrid_search(self, query: str, *, top_n: int = 10, where: dict | None = None):
        return QdrantBm25Backend().hybrid_search(query, top_n=top_n, where=where)


_BACKENDS["qdrant"] = QdrantBm25Backend

_active_backend: IndexBackend | None = None
_active_fingerprint: str = ""


def _backend_fingerprint(index_config: dict[str, Any] | None, name: str) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config
    from local_rag.org.context import get_active_org_id

    cfg = index_config or {}
    org_id = (get_active_org_id() or "").strip()
    catalog = resolve_active_vector_db_config(org_id or None)
    catalog_id = catalog.id if catalog is not None else ""
    return "|".join([
        name,
        org_id,
        catalog_id,
        str(cfg.get("path", "")),
        str(cfg.get("collection", "")),
        str(cfg.get("embedding_model", "")),
    ])


def resolve_backend_name(index_config: dict[str, Any] | None) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_catalog_db_type
    from local_rag.org.context import get_active_org_id

    org_id = get_active_org_id()
    catalog_type = resolve_catalog_db_type(org_id)
    if catalog_type in _VALID_BACKENDS:
        return catalog_type
    if index_config:
        manifest_backend = index_config.get("backend")
        if manifest_backend is not None and str(manifest_backend).strip():
            name = str(manifest_backend).strip().lower()
            if name in _VALID_BACKENDS:
                return name
    return resolve_active_vector_backend(None, org_id=org_id)


def get_index_backend(index_config: dict[str, Any] | None = None) -> IndexBackend:
    """Return singleton backend for the given manifest index config."""
    global _active_backend, _active_fingerprint
    name = resolve_backend_name(index_config)
    fingerprint = _backend_fingerprint(index_config, name)
    if _active_backend is not None and fingerprint == _active_fingerprint:
        return _active_backend
    cls = _BACKENDS.get(name)
    if cls is None:
        raise ValueError(f"Unsupported index backend: {name}")
    _active_fingerprint = fingerprint
    _active_backend = cls()
    return _active_backend


def reset_index_backend() -> None:
    global _active_backend, _active_fingerprint
    _active_backend = None
    _active_fingerprint = ""
