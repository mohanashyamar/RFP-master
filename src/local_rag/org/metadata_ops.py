"""Bulk chunk metadata updates for org-unified vector stores."""

from __future__ import annotations

from typing import Any

from local_rag.org.isolation import OrgIsolationError, require_org_id
from local_rag.org.storage import org_collection_name, org_vector_db_path, resolve_project_org_context
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.operations import _ancestor_tags


def _collection_for_org(org_id: str):
    import chromadb
    from local_rag.index.embedding_functions import ChromaEmbeddingFunction
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    from local_rag.vectorstore.chroma_client import create_chroma_client

    client = create_chroma_client(path=str(org_vector_db_path(org_id)))
    embed_fn = ChromaEmbeddingFunction(cfg.models.embedding_model, is_query=False)
    return client.get_collection(name=org_collection_name(org_id), embedding_function=embed_fn)


def retag_project_ids(project_ids: list[str]) -> dict[str, int]:
    """Update chunk metadata for ``project_ids`` from current workspace tree."""
    updated = 0
    by_org: dict[str, list[str]] = {}
    ws = load_workspace()
    for pid in project_ids:
        oid, node_id = resolve_project_org_context(pid)
        if not oid:
            continue
        by_org.setdefault(oid, []).append((pid, node_id))
    for org_id, entries in by_org.items():
        try:
            collection = _collection_for_org(org_id)
        except Exception as exc:
            raise OrgIsolationError(
                f"Cannot open org vector store for {org_id!r}: {exc}",
            ) from exc
        for project_id, node_id in entries:
            node = None
            for n in ws.nodes:
                if n.project_id == project_id:
                    node = n
                    break
            tags = _ancestor_tags(ws, node.parent_id) if node else {}
            rows = collection.get(where={"project_id": {"$eq": project_id}}, include=["metadatas"])
            ids = list(rows.get("ids") or [])
            metas = list(rows.get("metadatas") or [])
            if not ids:
                continue
            new_metas: list[dict[str, Any]] = []
            for meta in metas:
                row = dict(meta or {})
                row["project_id"] = project_id
                row["org_id"] = org_id
                if node_id:
                    row["structure_node_id"] = node_id
                for key, value in tags.items():
                    if value:
                        row[key] = str(value)
                new_metas.append(row)
            collection.update(ids=ids, metadatas=new_metas)
            updated += len(ids)
    if updated:
        from local_rag.workspace.metadata_stale import clear_metadata_stale
        clear_metadata_stale(project_ids)
    return {"chunks_updated": updated}


def purge_project_chunks(project_id: str) -> int:
    """Remove all chunks for ``project_id`` from the org vector store."""
    import chromadb

    org_id, _ = resolve_project_org_context(project_id)
    if not org_id:
        org_id = require_org_id()
    try:
        collection = _collection_for_org(org_id)
        rows = collection.get(where={"project_id": {"$eq": project_id}}, include=[])
        ids = list(rows.get("ids") or [])
        if ids:
            collection.delete(ids=ids)
        return len(ids)
    except OrgIsolationError:
        raise
    except chromadb.errors.NotFoundError:
        return 0
    except Exception as exc:
        raise OrgIsolationError(
            f"Failed to purge chunks for project {project_id!r} in org {org_id!r}: {exc}",
        ) from exc
