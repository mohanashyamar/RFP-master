"""Chunk counts for org-unified vector stores."""

from __future__ import annotations

from local_rag.org.storage import org_collection_name, org_vector_db_path
from local_rag.workspace.org import project_ids_for_org


def count_org_chunks(org_id: str) -> int:
    """Return total chunks in the org vector store, or 0 when unavailable."""
    if not org_vector_db_path(org_id).is_dir():
        return 0
    try:
        from local_rag.vectorstore.chroma_client import create_chroma_client

        client = create_chroma_client(path=str(org_vector_db_path(org_id)))
        coll = client.get_collection(org_collection_name(org_id))
        return int(coll.count())
    except Exception:
        return 0


def org_chunk_stats(org_id: str) -> dict[str, int]:
    """Aggregate chunk stats for dashboard display."""
    total = count_org_chunks(org_id)
    collections = len(project_ids_for_org(org_id))
    return {
        "chunk_count": total,
        "collection_count": collections,
    }
