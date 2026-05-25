"""ChromaDB collection setup and incremental persistence."""

from __future__ import annotations

from pathlib import Path

import chromadb

from local_rag.db_crypto import collection_add_batch
from local_rag.runtime_config.access import active_rag_config
from local_rag.ingest.chunking import file_hash
from local_rag.ingest.doc_enricher import enrich_chunk_payloads
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.logger import log


def open_chroma_collection(*, clean_first: bool, embedding_fn):
    """Return a Chroma collection, optionally wiping existing data."""
    cfg = active_rag_config()
    db_path = cfg.active_vector_db_path()
    collection_name = cfg.active_collection_name()
    client = chromadb.PersistentClient(path=str(db_path))
    if clean_first:
        try:
            client.delete_collection(collection_name)
            log.info("[2/5] Cleared existing collection (clean rebuild).")
        except Exception:
            pass
        return client.create_collection(
            name=collection_name,
            embedding_function=embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )
    try:
        collection = client.get_collection(
            name=collection_name,
            embedding_function=embedding_fn,
        )
        log.info(f"[2/5] Opened existing collection — {collection.count()} chunks.")
        return collection
    except Exception:
        collection = client.create_collection(
            name=collection_name,
            embedding_function=embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )
        log.info("[2/5] Created new collection.")
        return collection


def ingest_parsed_file(
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    ingested_at: str,
) -> tuple[int, int, int]:
    """Enrich and incrementally persist chunks for one file."""
    if parsed_chunks:
        parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks)
    ingest_batch_size = active_rag_config().ingest.batch_size

    def _batch_add(coll, embed, ids, docs, metas):
        for i in range(0, len(docs), ingest_batch_size):
            collection_add_batch(
                coll,
                embed,
                ids[i : i + ingest_batch_size],
                docs[i : i + ingest_batch_size],
                metas[i : i + ingest_batch_size],
                batch_size=ingest_batch_size,
            )

    return apply_incremental_ingest(
        collection,
        embedding_fn,
        filepath,
        parsed_chunks,
        doc_hash=file_hash(filepath),
        ingested_at=ingested_at,
        batch_add=_batch_add,
    )
