"""ingest_one_file.py
-------------------
Additive helper to ingest a single file into the local ChromaDB index.

Uses the same chunking and incremental diff as ``build_db.py``.

Usage:
    python ingest_one_file.py "D:\\path\\to\\new_document.xlsx"
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

import chromadb

from local_rag.index.bm25_store import rebuild_bm25_from_collection
from local_rag.index.embedding_functions import ChromaEmbeddingFunction
from local_rag.ingest.build_db import _file_hash, _process_file_chunks
from local_rag.ingest.doc_enricher import enrich_chunk_payloads
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.vectorstore import bump_kb_revision_marker


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python ingest_one_file.py <path-to-file>")
        return 1

    filepath = Path(sys.argv[1])
    if not filepath.exists():
        raise FileNotFoundError(filepath)

    print(f"Ingesting file: {filepath}")
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    client = chromadb.PersistentClient(path=str(cfg.active_vector_db_path()))
    embed_fn = ChromaEmbeddingFunction(cfg.models.embedding_model, is_query=False)

    try:
        collection = client.get_collection(
            name=cfg.active_collection_name(),
            embedding_function=embed_fn,
        )
        print(f"Found existing collection with {collection.count()} chunks.")
    except (chromadb.errors.NotFoundError, ValueError):
        collection = client.create_collection(
            name=cfg.active_collection_name(),
            embedding_function=embed_fn,
            metadata={"hnsw:space": "cosine"},
        )
        print("Created new collection.")

    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parsed_chunks = enrich_chunk_payloads(filepath, _process_file_chunks(str(filepath)))
    if not parsed_chunks:
        print("No chunks extracted from the file.")
        return 1

    from local_rag.db_crypto import collection_add_batch

    batch_size = max(1, int(cfg.ingest.batch_size or 10))

    def _batch_add(coll, embed, ids, docs, metas):
        collection_add_batch(coll, embed, ids, docs, metas, batch_size=batch_size)

    added, deleted, _unchanged = apply_incremental_ingest(
        collection,
        embed_fn,
        filepath,
        parsed_chunks,
        doc_hash=_file_hash(filepath),
        ingested_at=ingested_at,
        batch_add=_batch_add,
    )

    print("Rebuilding BM25 index from full collection...")
    rebuild_bm25_from_collection(collection)

    print(
        f"Finished: +{added} chunks, -{deleted} stale; "
        f"total collection size: {collection.count()} chunks."
    )
    bump_kb_revision_marker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
