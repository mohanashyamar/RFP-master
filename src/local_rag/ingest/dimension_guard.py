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
