"""Wipe vector index artifacts (Chroma collection + legacy BM25 files)."""

from __future__ import annotations

from pathlib import Path

import chromadb

from local_rag import config
from local_rag.logger import log


def wipe_vector_index(*, uploads_dir: Path | None = None) -> None:
    """
    Delete the active Chroma collection and legacy ``bm25_index.pkl`` if present.

    Does not remove upload staging directories — callers handle that separately.
    """
    db_path = config.active_vector_db_path()
    collection_name = config.active_collection_name()
    client = chromadb.PersistentClient(path=str(db_path))
    try:
        client.delete_collection(collection_name)
    except Exception as exc:
        log.warning("Index wipe: delete_collection %s: %s", collection_name, exc)
    bm25_path = db_path / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()
    if uploads_dir is not None and uploads_dir.exists():
        import shutil

        shutil.rmtree(uploads_dir, ignore_errors=True)
        uploads_dir.mkdir(parents=True, exist_ok=True)
