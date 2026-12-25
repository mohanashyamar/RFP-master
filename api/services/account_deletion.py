"""Purge data owned exclusively by a deleted account's solo organizations."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from local_rag.logger import log


def _project_ids(org_id: str) -> list[str]:
    from local_rag.workspace.org import project_ids_for_org

    try:
        return list(project_ids_for_org(org_id))
    except Exception as exc:
        log.warning("[auth] Could not list projects for solo org %s: %s", org_id, exc)
        return []


def _wipe_project_indexes(org_id: str, project_id: str) -> None:
    import os

    from local_rag.index.dense.project_store import open_dense_store_for_project, resolve_project_index
    from local_rag.org.storage import org_database, org_tenant, project_bm25_path
    from local_rag.project.loader import project_dir

    backend, collection, index = resolve_project_index(project_id)
    if backend in {"pgvector", "qdrant"}:
        if backend == "pgvector":
            from local_rag.db.pgvector_pool import is_pgvector_dsn_configured

            configured = is_pgvector_dsn_configured()
        else:
            configured = bool(os.getenv("QDRANT_URL", "").strip())
        if configured:
            store = open_dense_store_for_project(backend, collection=collection, org_id=org_id)
            wipe = getattr(store, "wipe_collection", None)
            if callable(wipe):
                wipe(org_id=org_id)
    elif os.getenv("CHROMA_HOST", "").strip():
        from local_rag.vectorstore.chroma_client import create_chroma_client

        tenant = str(index.get("tenant", "") or "").strip() or org_tenant(org_id)
        database = str(index.get("database", "") or "").strip() or org_database(org_id)
        client = create_chroma_client(tenant=tenant, database=database)
        try:
            client.delete_collection(collection)
        except Exception as exc:
            if "not found" not in str(exc).lower() and "does not exist" not in str(exc).lower():
                raise

    for bm25_dir in {project_bm25_path(org_id, project_id), project_dir(project_id) / "vector_db"}:
        _remove_bm25_files(bm25_dir)
    proj_root = project_dir(project_id)
    for subdir_name in ("uploads", "data", "vector_db", "bm25"):
        sub = proj_root / subdir_name
        if sub.is_dir():
            shutil.rmtree(sub, ignore_errors=True)
    for filename in ("kb.project.yaml", ".env", "library.design.yaml"):
        fpath = proj_root / filename
        if fpath.is_file():
            try:
                fpath.unlink()
            except OSError as exc:
                log.warning("[auth] Failed to remove project file %s: %s", fpath, exc)
    if proj_root.is_dir():
        shutil.rmtree(proj_root, ignore_errors=True)


def _remove_bm25_files(db_path: Path) -> None:
    if not db_path.is_dir():
        return
    for pattern in ("bm25*", "*bm25*"):
        for path in db_path.glob(pattern):
            try:
                if path.is_file():
                    path.unlink()
            except OSError as exc:
                log.warning("[auth] Failed to remove BM25 artifact %s: %s", path, exc)


def purge_solo_org_data(org_ids: list[str]) -> dict[str, Any]:
    """Delete uploads, dense vectors, and BM25 indexes for organizations the user solely owned."""
    summary: dict[str, Any] = {"orgs": [], "projects_purged": 0, "errors": []}
    for org_id in org_ids:
        summary["orgs"].append(org_id)
        for project_id in _project_ids(org_id):
            try:
                _wipe_project_indexes(org_id, project_id)
                summary["projects_purged"] += 1
            except Exception as exc:
                log.error("[auth] Solo-org purge failed org=%s project=%s: %s", org_id, project_id, exc)
                summary["errors"].append(f"{org_id}/{project_id}")
        try:
            from local_rag.org.storage import remove_org_workspace

            remove_org_workspace(org_id)
        except Exception as exc:
            log.warning("[auth] Solo-org workspace removal failed org=%s: %s", org_id, exc)
    return summary
