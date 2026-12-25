"""Backend-aware organization vector store provisioning and deprovisioning."""

from __future__ import annotations

import os
from typing import Any

from local_rag.logger import log

_SUPPORTED_BACKENDS = {"pgvector", "qdrant", "chroma"}


def resolve_org_vector_backend(org_id: str | None = None) -> str:
    """Resolve active vector backend for an organization (pgvector, qdrant, or chroma)."""
    try:
        from local_rag.db.vector_db_catalog_resolve import resolve_catalog_db_type

        catalog_type = resolve_catalog_db_type(org_id)
        if catalog_type and catalog_type.strip().lower() in _SUPPORTED_BACKENDS:
            return catalog_type.strip().lower()
    except Exception as exc:
        log.warning("[vector] catalog lookup failed for org_id=%r: %s", org_id, exc)
    env_backend = os.getenv("ACTIVE_VECTOR_BACKEND", "").strip().lower()
    if env_backend in _SUPPORTED_BACKENDS:
        return env_backend
    return "chroma"


def provision_org_vector_backend(org_id: str) -> str:
    """Provision backend resources for a newly created organization.

    Skips Chroma provisioning when the active backend is pgvector or qdrant.
    Returns the resolved backend name.
    """
    backend = resolve_org_vector_backend(org_id)
    if backend in {"pgvector", "qdrant"}:
        log.info(
            "[vector] Skipping Chroma org provisioning for org_id=%s (active backend=%s)",
            org_id,
            backend,
        )
        return backend
    from local_rag.vectorstore.chroma_client import provision_org_chroma

    provision_org_chroma(org_id)
    return backend


def _purge_dense_org_collections(
    backend: str,
    org_id: str,
    project_ids: list[str],
) -> tuple[int, list[str]]:
    from local_rag.index.dense.project_store import open_dense_store_for_project
    from local_rag.org.storage import project_collection_name
    from local_rag.project.loader import load_manifest

    deleted_chunks = 0
    purged_collections: list[str] = []
    for project_id in project_ids:
        manifest = load_manifest(project_id)
        index = manifest.index if manifest and isinstance(manifest.index, dict) else {}
        coll_name = str(index.get("collection") or "").strip() or project_collection_name(project_id)
        try:
            store = open_dense_store_for_project(backend, collection=coll_name, org_id=org_id)
            if store is None:
                continue
            deleted_chunks += int(store.wipe_collection(org_id=org_id))
            purged_collections.append(coll_name)
        except Exception as exc:
            log.warning(
                "[%s] org deprovision wipe failed org_id=%r collection=%r: %s",
                backend,
                org_id,
                coll_name,
                exc,
            )
    return deleted_chunks, purged_collections


def deprovision_org_vector_backend(
    org_id: str,
    *,
    project_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Purge vector data for an organization on its active backend."""
    backend = resolve_org_vector_backend(org_id)
    if backend in {"pgvector", "qdrant"}:
        pids = list(project_ids or [])
        if not pids:
            try:
                from local_rag.workspace.org import project_ids_for_org

                pids = project_ids_for_org(org_id)
            except Exception:
                pids = []
        deleted_chunks, collections = _purge_dense_org_collections(backend, org_id, pids)
        log.info(
            "[%s] Deprovisioned org_id=%s collections=%d deleted_chunks=%d",
            backend,
            org_id,
            len(collections),
            deleted_chunks,
        )
        return {
            "backend": backend,
            "collections": collections,
            "deleted_chunks": deleted_chunks,
        }
    from local_rag.vectorstore.chroma_client import purge_org_chroma

    collections = purge_org_chroma(org_id)
    return {
        "backend": "chroma",
        "collections": collections,
        "deleted_chunks": 0,
    }
