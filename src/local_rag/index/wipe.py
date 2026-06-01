"""Wipe vector index artifacts (Chroma collection + legacy BM25 files)."""

from __future__ import annotations

from pathlib import Path

import chromadb

from local_rag import config
from local_rag.logger import log


def wipe_vector_index(
    *,
    uploads_dir: Path | None = None,
    db_path: Path | None = None,
    collection_name: str | None = None,
    tenant: str | None = None,
    database: str | None = None,
) -> None:
    """
    Delete the active Chroma collection and legacy ``bm25_index.pkl`` if present.

    Does not remove upload staging directories — callers handle that separately.
    Pass explicit db_path/collection_name to target a specific project without relying on env.
    """
    _db_path = db_path or config.active_vector_db_path()
    _collection_name = collection_name or config.active_collection_name()
    _tenant = tenant if tenant is not None else config.active_tenant()
    _database = database if database is not None else config.active_database()
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    client = open_chroma_for_index(
        path=_db_path,
        tenant=_tenant,
        database=_database,
    )
    try:
        client.delete_collection(_collection_name)
    except Exception as exc:
        log.warning("Index wipe: delete_collection %s: %s", _collection_name, exc)
    bm25_path = _db_path / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()
    if uploads_dir is not None and uploads_dir.exists():
        import shutil

        shutil.rmtree(uploads_dir, ignore_errors=True)
        uploads_dir.mkdir(parents=True, exist_ok=True)
