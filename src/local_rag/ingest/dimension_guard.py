"""Pre-write embedding dimension and model identity checks for ingest."""

from __future__ import annotations

from local_rag.ingest.errors import DimensionMismatch
from local_rag.runtime_config.access import active_rag_config
from local_rag.vectorstore.chroma_load import validate_stored_dimensions


def collection_embedding_model(collection) -> str | None:
    meta = getattr(collection, "metadata", None) or {}
    if not isinstance(meta, dict):
        return None
    stored = meta.get("embedding_model")
    return str(stored).strip() if stored else None


def merge_collection_metadata(
    *,
    embedding_model: str,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    merged: dict[str, str] = {"embedding_model": embedding_model}
    if extra:
        merged.update(extra)
    return merged


def assert_embedding_model_compatible(collection, expected_model: str) -> None:
    """Raise ``DimensionMismatch`` when collection was built with a different model name."""
    stored = collection_embedding_model(collection)
    if not stored:
        return
    if stored != expected_model:
        raise DimensionMismatch(
            "Embedding model mismatch detected. "
            f"Collection was indexed with '{stored}', "
            f"but active embedding model is '{expected_model}'. "
            "Rebuild/re-ingest the vector collection after switching embedding model."
        )


def assert_embedding_dimension_compatible(collection, embed_fn_query) -> None:
    """Raise ``DimensionMismatch`` before writing when stored dims differ from the model."""
    cfg = active_rag_config()
    assert_embedding_model_compatible(collection, cfg.models.embedding_model)
    message = validate_stored_dimensions(
        collection,
        embed_fn_query,
        cfg.models.embedding_model,
    )
    if message:
        raise DimensionMismatch(message)


def _pgvector_stored_dimension(dense_store, org_id: str | None) -> int | None:
    oid = org_id
    if not oid:
        from local_rag.org.context import get_active_org_id

        oid = get_active_org_id()
    with dense_store._connection() as conn:
        row = conn.execute(
            f"""
            SELECT vector_dims(embedding)
            FROM {dense_store._table}
            WHERE collection = %s AND org_id = %s
            LIMIT 1
            """,
            (dense_store._collection, oid or ""),
        ).fetchone()
    if row and row[0]:
        return int(row[0])
    return None


def _qdrant_stored_dimension(dense_store) -> int | None:
    client = dense_store._client_instance()
    info = client.get_collection(dense_store._collection)
    params = getattr(info, "config", None)
    vectors = getattr(getattr(params, "params", None), "vectors", None)
    if vectors is None:
        return None
    size = getattr(vectors, "size", None)
    if size is not None:
        return int(size)
    if isinstance(vectors, dict):
        for spec in vectors.values():
            nested = getattr(spec, "size", None)
            if nested is not None:
                return int(nested)
    return None


def _stored_dense_dimension(dense_store, *, org_id: str | None = None) -> int | None:
    if dense_store is None:
        return None
    try:
        count = int(dense_store.count(org_id=org_id))
    except TypeError:
        count = int(dense_store.count())
    except Exception:
        count = 0
    if count <= 0:
        return None
    from local_rag.index.dense.pgvector_store import PgVectorDenseStore
    from local_rag.index.dense.qdrant_store import QdrantDenseStore

    if isinstance(dense_store, PgVectorDenseStore):
        return _pgvector_stored_dimension(dense_store, org_id)
    if isinstance(dense_store, QdrantDenseStore):
        return _qdrant_stored_dimension(dense_store)
    return None


def assert_dense_store_dimension_compatible(dense_store) -> None:
    """Raise ``DimensionMismatch`` when a dense backend stores a different vector size."""
    cfg = active_rag_config()
    from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
    from local_rag.org.context import get_active_org_id
    from local_rag.providers.factory import build_embedding_provider_for_model

    model_id = cfg.models.embedding_model
    query_fn = ProviderBackedEmbeddingFunction(
        model_id,
        build_embedding_provider_for_model(model_id),
        is_query=True,
    )
    probe = query_fn(["dimension probe"])
    expected = len(probe[0]) if probe else 0
    stored = _stored_dense_dimension(dense_store, org_id=get_active_org_id())
    if stored is None or expected <= 0:
        return
    if stored != expected:
        raise DimensionMismatch(
            "Embedding dimension mismatch detected. "
            f"Store vectors are {stored}-dimensional, "
            f"but active embedding model '{model_id}' produces {expected}-dimensional vectors. "
            "Run a clean reindex to drop stale HNSW indexes and rebuild the vector collection "
            "after switching embedding models."
        )
