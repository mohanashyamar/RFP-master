"""Backend-aware dense store resolution for project-scoped operations."""

from __future__ import annotations

from typing import Any

from local_rag.org.storage import project_collection_name, resolve_vector_index_for_project
from local_rag.project.loader import load_manifest


def resolve_project_index(project_id: str) -> tuple[str, str, dict[str, Any]]:
    """Return (backend, collection_name, index_block) for project_id."""
    manifest = load_manifest(project_id)
    index = resolve_vector_index_for_project(
        project_id,
        manifest.index if manifest else None,
    )
    backend = str(index.get("backend", "chroma")).strip().lower() or "chroma"
    collection = str(index.get("collection", project_collection_name(project_id))).strip() or project_collection_name(project_id)
    return backend, collection, index


def open_dense_store_for_project(
    backend: str,
    *,
    collection: str,
    org_id: str,
) -> Any | None:
    """Instantiate a dense vector store for pgvector or qdrant; None for Chroma."""
    if backend == "pgvector":
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        store = PgVectorDenseStore.from_runtime_config(org_id=org_id)
        store._collection = collection
        return store
    if backend == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        store = QdrantDenseStore.from_runtime_config(org_id=org_id)
        store._collection = collection
        return store
    return None
