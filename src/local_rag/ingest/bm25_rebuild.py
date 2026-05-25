"""BM25 sidecar rebuild after Chroma ingest."""

from __future__ import annotations

from local_rag.logger import log


def rebuild_bm25(collection) -> None:
    """Rebuild the BM25 sparse index from the full ChromaDB collection."""
    log.info("      Rebuilding BM25 keyword index from full corpus…")
    from local_rag.index.bm25_store import rebuild_bm25_from_collection
    rebuild_bm25_from_collection(collection)
