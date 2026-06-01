"""Bulk chunk metadata updates for organization vector stores."""

from __future__ import annotations

import chromadb

from local_rag.org.isolation import OrgIsolationError, require_org_id
from local_rag.org.metadata_retag import (
    ancestor_tags_for_project,
    build_retagged_metadatas,
    find_workspace_node,
    group_projects_by_org,
)
from local_rag.org.storage import (
    org_database,
    org_tenant,
    org_vector_db_path,
    project_collection_name,
    resolve_project_org_context,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest
from local_rag.workspace.loader import load_workspace


def _collection_for_project(project_id: str, org_id: str):
    from local_rag.vectorstore.chroma_client import create_chroma_client

    manifest = load_manifest(project_id)
    index = resolve_vector_index_for_project(
        project_id,
        manifest.index if manifest else None,
    )
    coll_name = str(index.get("collection", project_collection_name(project_id)))
    db_override = index.get("database")
    db_name = str(db_override).strip() if db_override else None
    client = create_chroma_client(
        path=str(org_vector_db_path(org_id)),
        tenant=org_tenant(org_id),
        database=org_database(org_id, db_name),
    )
    return client.get_collection(name=coll_name)


def _retag_project_in_org(
    org_id: str,
    project_id: str,
    node_id: str | None,
    ws,
) -> int:
    try:
        collection = _collection_for_project(project_id, org_id)
    except Exception as exc:
        raise OrgIsolationError(
            f"Cannot open vector store for {org_id!r}/{project_id!r}: {exc}",
        ) from exc
    node = find_workspace_node(ws, project_id)
    tags = ancestor_tags_for_project(ws, node)
    rows = collection.get(include=["metadatas"])
    ids = list(rows.get("ids") or [])
    metas = list(rows.get("metadatas") or [])
    if not ids:
        return 0
    new_metas = build_retagged_metadatas(
        metas=metas,
        project_id=project_id,
        org_id=org_id,
        node_id=node_id,
        tags=tags,
    )
    collection.update(ids=ids, metadatas=new_metas)
    return len(ids)


def retag_project_ids(project_ids: list[str]) -> dict[str, int]:
    """Update chunk metadata for ``project_ids`` from current workspace tree."""
    updated = 0
    ws = load_workspace()
    by_org = group_projects_by_org(project_ids, resolve_project_org_context)
    for org_id, entries in by_org.items():
        for project_id, node_id in entries:
            updated += _retag_project_in_org(org_id, project_id, node_id, ws)
    if updated:
        from local_rag.workspace.metadata_stale import clear_metadata_stale

        clear_metadata_stale(project_ids)
    return {"chunks_updated": updated}


def purge_project_chunks(project_id: str) -> int:
    """Remove all chunks for ``project_id`` from its Chroma collection."""
    org_id, _ = resolve_project_org_context(project_id)
    if not org_id:
        org_id = require_org_id()
    try:
        collection = _collection_for_project(project_id, org_id)
        rows = collection.get(include=[])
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
