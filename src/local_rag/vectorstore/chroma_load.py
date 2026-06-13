"""Chroma collection load helpers for VectorStoreManager."""

from __future__ import annotations

from typing import Any

import chromadb

from local_rag import config
from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
from local_rag.logger import log


def _collection_already_exists(exc: BaseException) -> bool:
    return "already exists" in str(exc).lower()


def open_existing_collection(
    client: Any,
    name: str,
    embedding_fn: ProviderBackedEmbeddingFunction | None = None,
):
    if embedding_fn is not None:
        try:
            return client.get_collection(name=name, embedding_function=embedding_fn)
        except ValueError:
            log.warning(
                "[chroma] Collection %r has a persisted embedding function; "
                "opening without binding a new one (caller supplies embeddings).",
                name,
            )
    return client.get_collection(name=name)


def create_collection_or_open(
    client: Any,
    name: str,
    *,
    embedding_fn: ProviderBackedEmbeddingFunction | None = None,
    metadata: dict[str, str] | None = None,
):
    kwargs: dict[str, object] = {"name": name, "metadata": metadata}
    if embedding_fn is not None:
        kwargs["embedding_function"] = embedding_fn
    try:
        return client.create_collection(**kwargs)
    except chromadb.errors.ChromaError as exc:
        if not _collection_already_exists(exc):
            raise
        log.warning("[chroma] Collection %r already exists; opening existing.", name)
        return open_existing_collection(client, name, embedding_fn)
    except Exception as exc:
        if not _collection_already_exists(exc):
            raise
        log.warning("[chroma] Collection %r already exists; opening existing.", name)
        return open_existing_collection(client, name, embedding_fn)


def load_provider_embedding_functions(
    provider,
    *,
    embedding_model: str,
) -> tuple[ProviderBackedEmbeddingFunction, ProviderBackedEmbeddingFunction]:
    embed_fn_doc = ProviderBackedEmbeddingFunction(
        embedding_model, provider, is_query=False,
    )
    embed_fn_query = ProviderBackedEmbeddingFunction(
        embedding_model, provider, is_query=True,
    )
    return embed_fn_doc, embed_fn_query


def open_or_create_collection(client: Any, embed_fn_doc: ProviderBackedEmbeddingFunction):
    name = config.active_collection_name()
    try:
        collection = open_existing_collection(client, name, embed_fn_doc)
    except chromadb.errors.NotFoundError:
        log.info("[vectorstore] Creating new empty collection '%s'", name)
        return create_collection_or_open(client, name, embedding_fn=embed_fn_doc)
    log.info("[vectorstore] Found existing collection with %d chunks", collection.count())
    return collection


def _first_embedding_length(stored_embeddings: object) -> int:
    if stored_embeddings is None:
        return 0
    try:
        n = len(stored_embeddings)
    except TypeError:
        return 0
    if n <= 0:
        return 0
    first = stored_embeddings[0]
    if first is None:
        return 0
    try:
        return len(first)
    except TypeError:
        return 0


def validate_stored_dimensions(collection, embed_fn_query, selected_model: str) -> str | None:
    count = collection.count()
    if count <= 0:
        return None
    try:
        probe_row = collection.get(limit=1, include=["embeddings"])
    except Exception as exc:
        log.warning("[vectorstore] Skipping dimension probe: %s", exc)
        return None
    stored_embeddings = probe_row.get("embeddings")
    stored_dimension = _first_embedding_length(stored_embeddings)
    if stored_dimension <= 0:
        return None
    active_dimension = embed_fn_query.get_embedding_dimension()
    if stored_dimension == active_dimension:
        return None
    message = (
        f"Embedding dimension mismatch. Collection '{config.active_collection_name()}' "
        f"expects {stored_dimension}, but '{selected_model}' produces {active_dimension}. "
        "Re-ingest after switching embedding model."
    )
    log.error("[vectorstore] %s", message)
    return message


def warn_hnsw_space(collection) -> None:
    try:
        coll_meta = dict(collection.metadata or {})
    except Exception:
        coll_meta = {}
    space = coll_meta.get("hnsw:space")
    has_space = space is not None and str(space).strip() != ""
    if has_space and str(space) != "cosine":
        log.warning("[vectorstore] Collection hnsw:space is '%s', not cosine.", space)
    elif not has_space:
        log.debug("[vectorstore] No hnsw:space in collection metadata — assuming cosine.")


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
