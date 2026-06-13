"""
UI-editable env keys and string defaults — derived from config registry.

Model ids come from the Postgres model_catalog table (or seed JSON fallback).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache

from local_rag.core.config_registry import (
    ALL_CONFIG_FIELDS,
    ALLOWED_CONFIG_KEYS,
)
from local_rag.logger import log

_MODEL_DEFAULT_KEYS = frozenset(
    {
        "EMBEDDING_MODEL",
        "RERANKER_MODEL",
        "EMBEDDING_QUERY_FAMILY",
        "INGEST_CHUNK_SIZE_TOKENS",
        "INGEST_CHUNK_OVERLAP_TOKENS",
    }
)


def _query_family_from_catalog(model_id: str) -> str:
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(model_id.strip())
    if spec is None:
        return "plain"
    style = str(spec.query_style or "").strip().lower()
    if style in ("bge", "plain"):
        return style
    fam = str(spec.embedding_family or "").strip().lower()
    if fam == "bge":
        return "bge"
    return "plain"


def _model_defaults_from_catalog() -> dict[str, str]:
    from local_rag.db.model_catalog_defaults import (
        default_chunk_tokens_for_embedding,
        default_embedding_repo_id,
        default_overlap_tokens_for_embedding,
        default_reranker_repo_id,
    )

    embed = (default_embedding_repo_id() or "").strip()
    rerank = (default_reranker_repo_id() or "").strip()
    if not embed or not rerank:
        log.critical(
            "Missing default catalog models — startup will fail: "
            "no active offline_embedding/offline_reranking rows"
        )
        raise RuntimeError(
            "No default embedding/reranker models in catalog — cannot resolve BUILTIN_DEFAULTS."
        )
    chunk_tokens = default_chunk_tokens_for_embedding(embed)
    overlap_tokens = default_overlap_tokens_for_embedding(embed, chunk_tokens)
    return {
        "EMBEDDING_MODEL": embed,
        "RERANKER_MODEL": rerank,
        "EMBEDDING_QUERY_FAMILY": _query_family_from_catalog(embed),
        "INGEST_CHUNK_SIZE_TOKENS": str(chunk_tokens),
        "INGEST_CHUNK_OVERLAP_TOKENS": str(overlap_tokens),
    }


def _allowed_defaults_from_registry() -> dict[str, str]:
    return {
        spec.env_key: spec.default
        for spec in ALL_CONFIG_FIELDS
        if spec.api_put_allowed
    }


@lru_cache(maxsize=1)
def _registry_defaults() -> dict[str, str]:
    return _allowed_defaults_from_registry()


@lru_cache(maxsize=1)
def _build_builtin_defaults() -> dict[str, str]:
    return {
        **_registry_defaults(),
        **_model_defaults_from_catalog(),
    }


class _LazyBuiltinDefaults(Mapping[str, str]):
    """Defer Postgres catalog reads until defaults are actually needed."""

    def __getitem__(self, key: str) -> str:
        if key in _MODEL_DEFAULT_KEYS:
            return _build_builtin_defaults()[key]
        return _registry_defaults()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(_build_builtin_defaults())

    def __len__(self) -> int:
        return len(_build_builtin_defaults())

    def get(self, key: str, default: str | None = None) -> str | None:
        try:
            return self[key]
        except KeyError:
            return default


BUILTIN_DEFAULTS: Mapping[str, str] = _LazyBuiltinDefaults()
