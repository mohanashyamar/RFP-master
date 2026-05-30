"""Migrate legacy per-project vector stores into org-unified storage."""

from __future__ import annotations

from pathlib import Path

from local_rag.config import PROJECT_ROOT
from local_rag.org.storage import (
    ensure_org_vector_store,
    org_collection_name,
    org_vector_db_path,
    resolve_project_org_context,
)
from local_rag.project.loader import load_manifest
from local_rag.workspace.org import project_ids_for_org


def _legacy_db_path(project_id: str) -> Path:
    return PROJECT_ROOT / "projects" / project_id / "vector_db"


def migrate_org_from_legacy(org_id: str) -> dict[str, int]:
    """
    Copy chunks from per-project Chroma paths into the org store with scope metadata.

    Idempotent for chunks already present in the org store (skips duplicate ids).
    """
    from local_rag.vectorstore.chroma_client import create_chroma_client

    ensure_org_vector_store(org_id)
    org_client = create_chroma_client(path=str(org_vector_db_path(org_id)))
    org_name = org_collection_name(org_id)
    try:
        org_coll = org_client.get_collection(org_name)
    except Exception:
        org_coll = org_client.create_collection(org_name)
    existing_ids = set()
    try:
        peek = org_coll.get(include=[])
        existing_ids = set(peek.get("ids") or [])
    except Exception:
        pass
    migrated = 0
    skipped = 0
    for project_id in project_ids_for_org(org_id):
        legacy_path = _legacy_db_path(project_id)
        if not legacy_path.is_dir():
            continue
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        legacy_name = str((manifest.index or {}).get("collection", f"{project_id}_kb"))
        legacy_client = create_chroma_client(path=str(legacy_path))
        try:
            legacy_coll = legacy_client.get_collection(legacy_name)
        except Exception:
            continue
        rows = legacy_coll.get(include=["documents", "embeddings", "metadatas"])
        ids = list(rows.get("ids") or [])
        if not ids:
            continue
        oid, node_id = resolve_project_org_context(project_id)
        docs = list(rows.get("documents") or [])
        embs = list(rows.get("embeddings") or [])
        metas = list(rows.get("metadatas") or [])
        add_ids: list[str] = []
        add_docs: list[str] = []
        add_embs: list = []
        add_metas: list[dict] = []
        for chunk_id, doc, emb, meta in zip(ids, docs, embs, metas):
            if chunk_id in existing_ids:
                skipped += 1
                continue
            row = dict(meta or {})
            row["project_id"] = project_id
            if oid:
                row["org_id"] = oid
            if node_id:
                row["structure_node_id"] = node_id
            add_ids.append(chunk_id)
            add_docs.append(doc)
            add_embs.append(emb)
            add_metas.append(row)
        if add_ids:
            org_coll.add(ids=add_ids, documents=add_docs, embeddings=add_embs, metadatas=add_metas)
            migrated += len(add_ids)
            existing_ids.update(add_ids)
    return {"migrated": migrated, "skipped": skipped}
