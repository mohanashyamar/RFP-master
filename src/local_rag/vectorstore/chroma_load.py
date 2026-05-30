"""Chroma collection load helpers for VectorStoreManager."""

from __future__ import annotations

from typing import Any

import chromadb

from local_rag import config
from local_rag.index.embedding_functions import ChromaEmbeddingFunction
from local_rag.logger import log


def _collection_already_exists(exc: BaseException) -> bool:
    return "already exists" in str(exc).lower()


def open_existing_collection(
    client: Any,
    name: str,
    embedding_fn: ChromaEmbeddingFunction | None = None,
):
    """Open a persisted collection; fall back when Chroma rejects a new embedding_fn."""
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
    embedding_fn: ChromaEmbeddingFunction | None = None,
    metadata: dict[str, str] | None = None,
):
    """Create a collection, or open it if another client created it concurrently."""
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


def load_embedding_functions(
    shared_st_model,
    *,
    embedding_model: str,
) -> tuple[ChromaEmbeddingFunction, ChromaEmbeddingFunction]:
    embed_fn_doc = ChromaEmbeddingFunction(
        embedding_model,
        is_query=False,
        shared_model=shared_st_model,
    )
    embed_fn_query = ChromaEmbeddingFunction(
        embedding_model,
        is_query=True,
        shared_model=shared_st_model,
    )
    return embed_fn_doc, embed_fn_query


def load_provider_embedding_functions(
    provider,
    *,
    embedding_model: str,
) -> tuple[ChromaEmbeddingFunction, ChromaEmbeddingFunction]:
    from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction

    embed_fn_doc = ProviderBackedEmbeddingFunction(
        embedding_model,
        provider,
        is_query=False,
    )
    embed_fn_query = ProviderBackedEmbeddingFunction(
        embedding_model,
        provider,
        is_query=True,
    )
    return embed_fn_doc, embed_fn_query


def _legacy_collection_owned_by_active_org(collection) -> bool:
    from local_rag.org.context import get_active_org_id

    active_org_id = (get_active_org_id() or "").strip()
    if not active_org_id:
        return True
    rows = collection.get(limit=20, include=["metadatas"])
    metadatas = list(rows.get("metadatas") or [])
    if not metadatas:
        return False
    row_org_ids = {
        str((meta or {}).get("org_id") or "").strip()
        for meta in metadatas
        if str((meta or {}).get("org_id") or "").strip()
    }
    if not row_org_ids:
        return False
    return row_org_ids == {active_org_id}


def open_or_create_collection(
    client: Any,
    embed_fn_doc: ChromaEmbeddingFunction,
):
    name = config.active_collection_name()
    from local_rag.org.storage import active_collection_name_candidates
    try:
        collection = open_existing_collection(client, name, embed_fn_doc)
    except chromadb.errors.NotFoundError:
        for legacy_name in active_collection_name_candidates(name):
            if legacy_name == name:
                continue
            try:
                collection = open_existing_collection(client, legacy_name, embed_fn_doc)
                if not _legacy_collection_owned_by_active_org(collection):
                    log.warning(
                        "[vectorstore] Skipping legacy collection '%s' for '%s' because org ownership "
                        "metadata does not match current org context.",
                        legacy_name,
                        name,
                    )
                    continue
                log.warning(
                    "[vectorstore] Using legacy org collection '%s' while '%s' is absent.",
                    legacy_name,
                    name,
                )
                return collection
            except chromadb.errors.NotFoundError:
                continue
        log.info(f"[vectorstore] Creating new empty collection '{name}'")
        return create_collection_or_open(
            client,
            name,
            embedding_fn=embed_fn_doc,
        )
    log.info(f"[vectorstore] Found existing collection with {collection.count()} chunks")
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
        log.warning(
            "[vectorstore] Skipping dimension probe for collection %r due to Chroma read error: %s",
            config.active_collection_name(),
            exc,
        )
        return None
    stored_embeddings = probe_row.get("embeddings")
    stored_dimension = _first_embedding_length(stored_embeddings)
    if stored_dimension <= 0:
        return None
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
        log.debug(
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
