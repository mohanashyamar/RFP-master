"""Organization-level indexed chunk statistics across active vector backends."""

from __future__ import annotations

from local_rag.index.dense.project_store import open_dense_store_for_project
from local_rag.org.storage import (
    org_database,
    org_tenant,
    project_collection_name,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest
from local_rag.workspace.org import project_ids_for_org


def _count_collection(client, name: str) -> int:
    try:
        coll = client.get_collection(name=name)
        return int(coll.count())
    except Exception:
        return 0


def _count_dense_backend(backend: str, *, collection: str, org_id: str) -> int:
    from local_rag.logger import log

    try:
        store = open_dense_store_for_project(
            backend,
            collection=collection,
            org_id=org_id,
        )
        if store is None:
            return 0
        return int(store.count(org_id=org_id))
    except Exception as exc:
        log.warning("[%s] org_chunk_stats count for %r/%r: %s", backend, org_id, collection, exc)
        return 0


def org_chunk_stats(org_id: str) -> dict[str, int]:
    from local_rag.logger import log
    from local_rag.vectorstore.chroma_client import create_chroma_client

    project_ids = project_ids_for_org(org_id)
    if not project_ids:
        return {"chunk_count": 0, "collection_count": 0}

    chroma_client = None
    chroma_failed = False
    total = 0
    collection_count = 0
    for project_id in project_ids:
        manifest = load_manifest(project_id)
        index = resolve_vector_index_for_project(
            project_id,
            manifest.index if manifest else None,
        )
        backend = str(index.get("backend", "chroma")).strip().lower() or "chroma"
        coll_name = str(index.get("collection", project_collection_name(project_id)))
        if backend in {"pgvector", "qdrant"}:
            count = _count_dense_backend(backend, collection=coll_name, org_id=org_id)
        else:
            if chroma_client is None and not chroma_failed:
                try:
                    chroma_client = create_chroma_client(
                        tenant=org_tenant(org_id),
                        database=org_database(org_id),
                    )
                except Exception as exc:
                    log.warning("[chroma] org_chunk_stats client for %r: %s", org_id, exc)
                    chroma_failed = True
            count = _count_collection(chroma_client, coll_name) if chroma_client is not None else 0
        if count > 0:
            collection_count += 1
        total += count
    return {"chunk_count": total, "collection_count": collection_count}
