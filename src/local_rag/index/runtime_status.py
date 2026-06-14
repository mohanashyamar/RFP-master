"""Backend-aware vector store status for health probes and search gates."""

from __future__ import annotations

from typing import Any

from local_rag.index.registry import get_index_backend, resolve_backend_name
from local_rag.index.types import KBStatus


def resolve_active_index_config() -> dict[str, Any] | None:
    """Manifest index block for the active request or active KB project."""
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception:
        pass
    try:
        from local_rag.org.context import get_active_org_id
        from local_rag.org.runtime import manifest_with_resolved_index
        from local_rag.org.storage import resolve_vector_index_for_project
        from local_rag.project.context import get_active_project_id
        from local_rag.project.loader import load_manifest

        project_id = get_active_project_id()
        if not project_id:
            return None
        manifest = load_manifest(project_id)
        if manifest is None:
            return None
        org_id = get_active_org_id()
        if org_id:
            scoped = manifest_with_resolved_index(manifest, org_id)
            index = getattr(scoped, "index", None)
            return index if isinstance(index, dict) else None
        raw_index = getattr(manifest, "index", None)
        return resolve_vector_index_for_project(
            project_id,
            raw_index if isinstance(raw_index, dict) else None,
        )
    except Exception:
        return None


def active_backend_name() -> str:
    return resolve_backend_name(resolve_active_index_config())


def requires_chroma_connectivity() -> bool:
    if active_backend_name() != "chroma":
        return False
    from local_rag.vectorstore.chroma_client import chroma_http_enabled

    return chroma_http_enabled()


def active_vector_store_status() -> KBStatus:
    return get_index_backend(resolve_active_index_config()).status()


def active_vector_store_ready() -> bool:
    return get_index_backend(resolve_active_index_config()).is_ready()


def active_dense_chunk_count() -> int:
    if active_backend_name() == "chroma":
        from local_rag.vectorstore.cache import get_db

        return get_db().count()
    from local_rag.index.dense.factory import resolve_runtime_dense_store
    from local_rag.org.context import get_active_org_id

    return resolve_runtime_dense_store().count(org_id=get_active_org_id())


def load_active_vector_store() -> bool:
    return get_index_backend(resolve_active_index_config()).load()
