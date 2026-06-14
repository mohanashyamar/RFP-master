"""Unified vector engine abstraction and factory."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Any

from local_rag.logger import log

_VALID_BACKENDS = frozenset({"pgvector", "chroma", "qdrant"})


def resolve_active_vector_backend(
    manifest_backend: str | None = None,
    *,
    org_id: str | None = None,
) -> str:
    """Resolve backend: manifest > org migration config > catalog > env > pgvector."""
    if manifest_backend and str(manifest_backend).strip():
        name = str(manifest_backend).strip().lower()
        if name in _VALID_BACKENDS:
            return name
    oid = (org_id or "").strip()
    if not oid:
        from local_rag.org.context import get_active_org_id

        oid = (get_active_org_id() or "").strip()
    if oid:
        from local_rag.db.vector_backend_config_store import resolve_org_vector_backend

        org_backend = resolve_org_vector_backend(oid)
        if org_backend and org_backend in _VALID_BACKENDS:
            return org_backend
    from local_rag.db.vector_db_catalog_resolve import resolve_catalog_db_type

    catalog_type = resolve_catalog_db_type(oid or None)
    if catalog_type and catalog_type in _VALID_BACKENDS:
        return catalog_type
    env_val = os.getenv("ACTIVE_VECTOR_BACKEND", "pgvector").strip().lower()
    if env_val in _VALID_BACKENDS:
        return env_val
    return "pgvector"


class VectorEngine(ABC):
    """Unified interface for vector CRUD with mandatory tenant isolation."""

    @abstractmethod
    def create_collection(self, collection_name: str, dimension: int) -> bool:
        """Initialize logical collection with indexes; idempotent."""

    @abstractmethod
    def upsert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        documents: list[str],
        payloads: list[dict[str, Any]],
    ) -> int:
        """Insert or update pre-computed vectors; returns rows written."""

    @abstractmethod
    def query(
        self,
        collection_name: str,
        vector: list[float],
        top_k: int,
        org_id: str,
        filter_dict: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """ANN search scoped to org_id; returns {id, document, score, payload}."""

    @abstractmethod
    def count(self, collection_name: str, org_id: str) -> int:
        """Row count for collection scoped to org_id."""

    @abstractmethod
    def iter_batches(
        self,
        collection_name: str,
        org_id: str,
        batch_size: int = 2000,
    ) -> Iterator[tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]]:
        """Yield migration batches: (ids, vectors, documents, payloads)."""

    @abstractmethod
    def is_ready(self) -> bool:
        """Backend connectivity and schema readiness check."""


def get_vector_engine(backend: str | None = None, *, org_id: str | None = None) -> VectorEngine:
    """Return engine for named backend; defaults to pgvector."""
    from local_rag.org.context import get_active_org_id

    oid = (org_id or get_active_org_id() or "").strip() or None
    resolved = resolve_active_vector_backend(backend, org_id=oid)
    from local_rag.index.engines.chroma_engine import ChromaEngine
    from local_rag.index.engines.pgvector_engine import PgVectorEngine
    from local_rag.index.engines.qdrant_engine import QdrantEngine

    if resolved == "chroma":
        return ChromaEngine(org_id=oid)
    if resolved == "qdrant":
        from local_rag.db.vector_db_catalog_resolve import resolve_qdrant_url_from_catalog

        url = resolve_qdrant_url_from_catalog(oid) or os.getenv("QDRANT_URL", "").strip() or None
        return QdrantEngine(url=url, org_id=oid)
    if resolved == "pgvector":
        return PgVectorEngine()
    raise ValueError(f"Unknown vector backend: {resolved!r}")
