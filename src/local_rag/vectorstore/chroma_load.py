"""Chroma collection load helpers for VectorStoreManager."""

from __future__ import annotations

import chromadb

from local_rag import config
from local_rag.index.embedding_functions import ChromaEmbeddingFunction
from local_rag.logger import log


def load_embedding_functions(shared_st_model) -> tuple[ChromaEmbeddingFunction, ChromaEmbeddingFunction]:
    embed_fn_doc = ChromaEmbeddingFunction(
        config.EMBEDDING_MODEL,
        is_query=False,
        shared_model=shared_st_model,
    )
    embed_fn_query = ChromaEmbeddingFunction(
        config.EMBEDDING_MODEL,
        is_query=True,
        shared_model=shared_st_model,
    )
    return embed_fn_doc, embed_fn_query


def open_or_create_collection(
    client: chromadb.PersistentClient,
    embed_fn_doc: ChromaEmbeddingFunction,
):
    try:
        collection = client.get_collection(
            name=config.active_collection_name(),
            embedding_function=embed_fn_doc,
        )
        log.info(f"[vectorstore] Found existing collection with {collection.count()} chunks")
        return collection
    except (chromadb.errors.NotFoundError, ValueError):
        log.info(f"[vectorstore] Creating new empty collection '{config.active_collection_name()}'")
        return client.create_collection(
            name=config.active_collection_name(),
            embedding_function=embed_fn_doc,
        )


def validate_stored_dimensions(collection, embed_fn_query, selected_model: str) -> str | None:
    count = collection.count()
    if count <= 0:
        return None
    probe_row = collection.get(limit=1, include=["embeddings"])
    stored_embeddings = probe_row.get("embeddings") or []
    if not stored_embeddings or len(stored_embeddings[0]) <= 0:
        return None
    stored_dimension = len(stored_embeddings[0])
    active_dimension = embed_fn_query.get_embedding_dimension()
    if stored_dimension == active_dimension:
        return None
    message = (
        "Embedding dimension mismatch detected. "
        f"Collection '{config.active_collection_name()}' expects dimension {stored_dimension}, "
        f"but active embedding model '{selected_model}' produces dimension {active_dimension}. "
        "Rebuild/re-ingest the vector collection after switching embedding model/provider."
    )
    log.error(f"[vectorstore] {message}")
    return message


def warn_hnsw_space(collection) -> None:
    try:
        coll_meta = dict(collection.metadata or {})
    except Exception:
        coll_meta = {}
    space = coll_meta.get("hnsw:space")
    has_space = space is not None and str(space).strip() != ""
    if has_space and str(space) != "cosine":
        log.warning(
            f"[vectorstore] Collection hnsw:space is '{space}', not cosine — "
            "similarity_from_chroma_cosine_distance may not match retrieval metric."
        )
    elif not has_space:
        log.warning(
            "[vectorstore] Collection metadata has no hnsw:space — "
            "assuming cosine for dense similarity conversion."
        )


def list_source_files(collection) -> list[str]:
    try:
        all_meta = collection.get(include=["metadatas"])
        return sorted({
            meta.get("source", "Unknown")
            for meta in (all_meta.get("metadatas") or [])
            if meta.get("source")
        })
    except Exception:
        return []
