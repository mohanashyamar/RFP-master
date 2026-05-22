"""Bench playground file catalog and lightweight status (no embedding reload)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb

from local_rag.bench.paths import BENCH_COLLECTION_NAME, bench_uploads_path, bench_vector_db_path
from local_rag.index.bm25_store import BM25_HMAC_NAME, BM25_JSON_NAME, BM25_PICKLE_NAME, rebuild_bm25_from_collection
from local_rag.index.source_catalog import chroma_indexed_sources, list_upload_catalog
from local_rag.vectorstore import bump_kb_revision_marker


def list_bench_upload_catalog() -> dict:
    """Indexed + staged files for ``vector_db/_bench`` (light Chroma read)."""
    indexed, hashes = chroma_indexed_sources(bench_vector_db_path(), BENCH_COLLECTION_NAME)
    return list_upload_catalog(bench_uploads_path(), indexed_sources=indexed, indexed_hashes=hashes)


def bench_playground_status() -> dict[str, Any]:
    """Chunk/source summary without loading SentenceTransformer (for health/dashboard polls)."""
    db_path = bench_vector_db_path()
    indexed, _ = chroma_indexed_sources(db_path, BENCH_COLLECTION_NAME)
    chunk_count = sum(int(info.get("chunk_count", 0)) for info in indexed.values())
    source_files = sorted(indexed.keys())
    ready = chunk_count > 0 or any(
        p.is_file() for p in bench_uploads_path().rglob("*") if p.suffix
    )
    return {
        "ready": ready,
        "chunk_count": chunk_count,
        "source_files": source_files,
        "document_count": len(source_files),
        "db_path": str(db_path),
        "embedding_model": None,
        "message": "Playground index is ready." if ready else "Upload files and run Ingest.",
        "surface": "bench_playground",
    }


def refresh_bench_after_ingest() -> None:
    """
    After subprocess ingest: rebuild BM25 on disk and refresh in-process caches if already bound to bench.
    """
    from local_rag import config, vectorstore

    db_path = bench_vector_db_path()
    client = chromadb.PersistentClient(path=str(db_path.resolve()))
    try:
        collection = client.get_collection(name=BENCH_COLLECTION_NAME)
    except Exception:
        return
    rebuild_bm25_from_collection(collection, db_path=db_path)
    bump_kb_revision_marker()
    from local_rag.index import operations as index_ops
    if vectorstore.is_ready():
        index_ops.rebuild_sparse_index()


def wipe_bench_bm25_files(db_path: Path | None = None) -> None:
    target = db_path or bench_vector_db_path()
    for name in (BM25_PICKLE_NAME, BM25_JSON_NAME, BM25_HMAC_NAME):
        (target / name).unlink(missing_ok=True)


def delete_bench_indexed_source(filename: str) -> None:
    """Remove one source from bench Chroma + BM25 without reloading embeddings."""
    from local_rag import vectorstore

    db_path = bench_vector_db_path()
    client = chromadb.PersistentClient(path=str(db_path.resolve()))
    collection = client.get_collection(name=BENCH_COLLECTION_NAME)
    collection.delete(where={"source": {"$eq": filename}})
    rebuild_bm25_from_collection(collection, db_path=db_path)
    bump_kb_revision_marker()
    if vectorstore.is_ready():
        from local_rag.index import operations as index_ops
        index_ops.rebuild_sparse_index()
