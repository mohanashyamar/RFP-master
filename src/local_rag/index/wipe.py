"""Wipe vector index artifacts (dense store + BM25 sidecar)."""

from __future__ import annotations

from pathlib import Path

from local_rag import config
from local_rag.logger import log


def _resolve_active_backend() -> str:
    from local_rag.index.registry import resolve_backend_name
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    index = getattr(manifest, "index", None) if manifest is not None else None
    index_cfg = index if isinstance(index, dict) else None
    return resolve_backend_name(index_cfg)


def _wipe_chroma_collection(
    *,
    collection_name: str,
    tenant: str | None,
    database: str | None,
) -> None:
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    client = open_chroma_for_index(tenant=tenant, database=database)
    try:
        client.delete_collection(collection_name)
    except Exception as exc:
        log.warning("Index wipe: delete_collection %s: %s", collection_name, exc)


def _wipe_dense_backend(
    *,
    org_id: str | None,
    backend: str,
    collection_name: str | None = None,
) -> int:
    from local_rag.index.dense.factory import resolve_runtime_dense_store

    store = resolve_runtime_dense_store()
    if collection_name and hasattr(store, "_collection"):
        store._collection = collection_name
    wipe = getattr(store, "wipe_collection", None)
    if not callable(wipe):
        log.warning("Index wipe: backend %s store has no wipe_collection — skipped", backend)
        return 0
    try:
        deleted = int(wipe(org_id=org_id))
        log.info("Index wipe: %s removed %d chunks for org=%s", backend, deleted, org_id or "")
        return deleted
    except Exception as exc:
        log.warning("Index wipe: %s wipe_collection failed: %s", backend, exc)
        return 0


def _wipe_bm25_artifacts(db_path: Path) -> None:
    bm25_path = db_path / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()
    from local_rag.index.bm25_object_storage import delete_bm25_sidecar

    delete_bm25_sidecar(db_path)


def wipe_vector_index(
    *,
    uploads_dir: Path | None = None,
    db_path: Path | None = None,
    collection_name: str | None = None,
    tenant: str | None = None,
    database: str | None = None,
    org_id: str | None = None,
) -> None:
    """
    Delete the active dense index and BM25 sidecar for the current backend.

    Does not remove upload staging directories — callers handle that separately.
    Pass explicit collection_name/tenant/database to target a specific project scope.
    """
    _collection_name = collection_name or config.active_collection_name()
    _tenant = tenant if tenant is not None else config.active_tenant()
    _database = database if database is not None else config.active_database()
    backend = _resolve_active_backend()
    if backend == "chroma":
        _wipe_chroma_collection(
            collection_name=_collection_name,
            tenant=_tenant,
            database=_database,
        )
    elif backend in {"pgvector", "qdrant"}:
        _wipe_dense_backend(
            org_id=org_id,
            backend=backend,
            collection_name=collection_name,
        )
    else:
        log.warning("Index wipe: unsupported backend %r — dense wipe skipped", backend)
    if db_path is not None:
        _wipe_bm25_artifacts(db_path)
    else:
        bm25_dir = config.active_bm25_path()
        vec_dir = config.active_vector_db_path()
        _wipe_bm25_artifacts(bm25_dir)
        if vec_dir.resolve() != bm25_dir.resolve():
            _wipe_bm25_artifacts(vec_dir)
    from local_rag.index.bm25_sidecar import reset_bm25_sidecar

    reset_bm25_sidecar()
    if uploads_dir is not None and uploads_dir.exists():
        import shutil

        shutil.rmtree(uploads_dir, ignore_errors=True)
        uploads_dir.mkdir(parents=True, exist_ok=True)
