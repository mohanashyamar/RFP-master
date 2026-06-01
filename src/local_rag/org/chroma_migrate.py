"""Explicit Chroma legacy collection scan/migration (not used on ingest file-list hot paths)."""

from __future__ import annotations

from typing import Any

from local_rag.org.storage import (
    org_database,
    org_tenant,
    org_vector_db_path,
    project_collection_name,
    resolve_vector_index_for_project,
)
from local_rag.org.storage import validate_org_id_segment
from local_rag.project.loader import load_manifest
from local_rag.vectorstore.chroma_client import (
    chroma_http_enabled,
    create_chroma_client,
    provision_org_chroma,
)
from local_rag.workspace.org import project_ids_for_org


def org_collection_legacy_candidates(org_id: str) -> list[str]:
    """
    Pre-per-project collection names that may still hold chunks for an org.

    Migration/reporting only — do not use when listing staged uploads for ingest.
    """
    validate_org_id_segment(org_id)
    from local_rag import config

    candidates: list[str] = []
    global_name = str(getattr(config, "COLLECTION_NAME", "") or "").strip()
    if global_name:
        candidates.append(global_name)
    for legacy in ("kb", "smartd_kb"):
        if legacy not in candidates:
            candidates.append(legacy)
    return candidates


def _collection_chunk_count(client: Any, name: str) -> int | None:
    try:
        collection = client.get_collection(name=name)
        return int(collection.count())
    except Exception:
        return None


def migrate_org_chroma_report(org_id: str, *, provision: bool = True) -> dict[str, Any]:
    """
    Provision org Chroma tenant/database (HTTP mode) and report chunk counts for
    legacy collection names vs current per-project collections.
    """
    validate_org_id_segment(org_id)
    if provision and chroma_http_enabled():
        provision_org_chroma(org_id)
    db_path = org_vector_db_path(org_id)
    client = create_chroma_client(
        path=str(db_path),
        tenant=org_tenant(org_id),
        database=org_database(org_id),
    )
    legacy: dict[str, int | None] = {}
    for name in org_collection_legacy_candidates(org_id):
        legacy[name] = _collection_chunk_count(client, name)
    projects: dict[str, dict[str, Any]] = {}
    for project_id in project_ids_for_org(org_id):
        manifest = load_manifest(project_id)
        index = resolve_vector_index_for_project(
            project_id,
            manifest.index if manifest else None,
        )
        coll_name = str(
            index.get("collection", project_collection_name(project_id)),
        ).strip()
        projects[project_id] = {
            "collection": coll_name,
            "chunk_count": _collection_chunk_count(client, coll_name),
        }
    return {
        "org_id": org_id,
        "http_mode": chroma_http_enabled(),
        "legacy_collections": legacy,
        "projects": projects,
    }
