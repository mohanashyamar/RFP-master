"""Organization-level Chroma chunk statistics."""

from __future__ import annotations

from local_rag.org.storage import (
    org_database,
    org_tenant,
    org_vector_db_path,
    project_collection_name,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest
from local_rag.workspace.org import project_ids_for_org


def _count_collection(client: object, name: str) -> int:
    try:
        coll = client.get_collection(name)
        return int(coll.count())
    except Exception:
        return 0


def org_chunk_stats(org_id: str) -> dict[str, int]:
    from local_rag.logger import log
    from local_rag.vectorstore.chroma_client import create_chroma_client

    tenant = org_tenant(org_id)
    database = org_database(org_id)
    try:
        client = create_chroma_client(
            path=str(org_vector_db_path(org_id)),
            tenant=tenant,
            database=database,
        )
    except Exception as exc:
        log.warning("[chroma] org_chunk_stats client for %r: %s", org_id, exc)
        return {"chunk_count": 0, "collection_count": 0}
    project_ids = project_ids_for_org(org_id)
    total = 0
    collection_count = 0
    for project_id in project_ids:
        manifest = load_manifest(project_id)
        index = resolve_vector_index_for_project(
            project_id,
            manifest.index if manifest else None,
        )
        coll_name = str(index.get("collection", project_collection_name(project_id)))
        count = _count_collection(client, coll_name)
        if count > 0:
            collection_count += 1
        total += count
    return {"chunk_count": total, "collection_count": collection_count}
