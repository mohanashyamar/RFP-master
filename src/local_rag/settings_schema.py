"""
UI-editable env keys and string defaults — derived from config registry.

Model ids and server URLs come from models/search_stacks.json and models/*.json —
not from .env example templates.
"""

from __future__ import annotations

from local_rag.core.config_registry import (
    ALL_CONFIG_FIELDS,
    ALLOWED_CONFIG_KEYS,
)


def _query_family_from_catalog(model_id: str) -> str:
    from local_rag.models.product_data import catalog_models_by_id

    row = catalog_models_by_id().get(model_id.strip())
    if not row:
        return "plain"
    style = str(row.get("query_style", "") or "").strip().lower()
    if style in ("bge", "plain"):
        return style
    fam = str(row.get("embedding_family", "") or "").strip().lower()
    if fam == "bge":
        return "bge"
    return "plain"


def _model_defaults_from_search_stacks() -> dict[str, str]:
    from local_rag.models.product_data import default_stack_row

    row = default_stack_row()
    if not row:
        raise RuntimeError(
            "models/search_stacks.json is missing or has no default_stack_id — "
            "cannot resolve EMBEDDING_MODEL / RERANKER_MODEL defaults."
        )
    embed = str(row.get("embedding_model", "") or "").strip()
    rerank = str(row.get("reranker_model", "") or "").strip()
    if not embed or not rerank:
        raise RuntimeError("default search stack must define embedding_model and reranker_model")
    return {
        "EMBEDDING_MODEL": embed,
        "RERANKER_MODEL": rerank,
        "EMBEDDING_QUERY_FAMILY": _query_family_from_catalog(embed),
        "INGEST_CHUNK_SIZE_TOKENS": str(row.get("chunk_tokens", 1024)),
        "INGEST_CHUNK_OVERLAP_TOKENS": str(row.get("overlap_tokens", 128)),
    }


def _allowed_defaults_from_registry() -> dict[str, str]:
    return {
        spec.env_key: spec.default
        for spec in ALL_CONFIG_FIELDS
        if spec.api_put_allowed
    }


def _build_builtin_defaults() -> dict[str, str]:
    model_defaults = _model_defaults_from_search_stacks()
    return {
        **_allowed_defaults_from_registry(),
        **model_defaults,
    }


BUILTIN_DEFAULTS: dict[str, str] = _build_builtin_defaults()
