"""
Typed settings (pydantic-settings) for programmatic and test use.

Built from the merged runtime resolver (defaults → profile → env → manifest).
"""

from __future__ import annotations

import warnings
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from local_rag.config import PROJECT_ROOT, get_runtime_config
from local_rag.runtime_config.parse import parse_bool_env, parse_positive_float_env, parse_positive_int_env
from local_rag.settings_schema import BUILTIN_DEFAULTS


def _runtime() -> dict[str, str]:
    return get_runtime_config()


class Settings(BaseSettings):
    """Runtime configuration snapshot."""

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    project_root: Path = Field(default_factory=lambda: PROJECT_ROOT)
    vector_db_path: str = Field(default="vector_db")
    knowledge_base_path: str = Field(default="knowledge_base")
    collection_name: str = Field(default_factory=lambda: BUILTIN_DEFAULTS["COLLECTION_NAME"])
    embedding_model: str = Field(default_factory=lambda: BUILTIN_DEFAULTS["EMBEDDING_MODEL"])
    reranker_model: str = Field(default_factory=lambda: BUILTIN_DEFAULTS["RERANKER_MODEL"])
    retrieval_confidence_threshold: float = Field(default=0.45)
    retrieval_confidence_margin: float = Field(default=0.05)
    retrieval_enable_rescue: bool = Field(default=False)
    vector_fetch_per_query: int = Field(default=10)
    rerank_pool_multiplier: int = Field(default=4)
    rrf_k: int = Field(default=60)
    query_variant_mode: str = Field(default="smart")
    ingest_chunk_size_tokens: int = Field(default=512)
    mcp_log_redact: bool = Field(default=True)
    mcp_require_local_inference: bool = Field(default=True)

    def active_vector_db_path(self) -> Path:
        raw = self.vector_db_path
        p = Path(raw)
        return p if p.is_absolute() else self.project_root / raw

    def active_collection_name(self) -> str:
        return self.collection_name

    @classmethod
    def from_snapshot(cls, snapshot: object) -> Settings:
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        if not isinstance(snapshot, RuntimeSnapshot):
            raise TypeError("snapshot must be RuntimeSnapshot")
        raw = dict(snapshot.values)
        return cls.from_runtime_values(raw)

    @classmethod
    def from_runtime_values(cls, raw: dict[str, str]) -> Settings:
        return cls(
            vector_db_path=raw.get("VECTOR_DB_PATH", "vector_db"),
            knowledge_base_path=raw.get("KNOWLEDGE_BASE_PATH", "knowledge_base"),
            collection_name=raw.get("COLLECTION_NAME", BUILTIN_DEFAULTS["COLLECTION_NAME"]),
            embedding_model=raw.get("EMBEDDING_MODEL", BUILTIN_DEFAULTS["EMBEDDING_MODEL"]),
            reranker_model=raw.get("RERANKER_MODEL", BUILTIN_DEFAULTS["RERANKER_MODEL"]),
            retrieval_confidence_threshold=parse_positive_float_env(
                "RETRIEVAL_CONFIDENCE_THRESHOLD",
                raw.get("RETRIEVAL_CONFIDENCE_THRESHOLD"),
                0.45,
            ),
            retrieval_confidence_margin=parse_positive_float_env(
                "RETRIEVAL_CONFIDENCE_MARGIN",
                raw.get("RETRIEVAL_CONFIDENCE_MARGIN"),
                0.05,
            ),
            retrieval_enable_rescue=parse_bool_env(raw.get("RETRIEVAL_ENABLE_RESCUE")),
            vector_fetch_per_query=parse_positive_int_env(
                "VECTOR_FETCH_PER_QUERY", raw.get("VECTOR_FETCH_PER_QUERY"), 10,
            ),
            rerank_pool_multiplier=parse_positive_int_env(
                "RERANK_POOL_MULTIPLIER", raw.get("RERANK_POOL_MULTIPLIER"), 4,
            ),
            rrf_k=parse_positive_int_env("RRF_K", raw.get("RRF_K"), 60),
            query_variant_mode=raw.get("QUERY_VARIANT_MODE", "smart"),
            ingest_chunk_size_tokens=parse_positive_int_env(
                "INGEST_CHUNK_SIZE_TOKENS", raw.get("INGEST_CHUNK_SIZE_TOKENS"), 512,
            ),
            mcp_log_redact=parse_bool_env(raw.get("MCP_LOG_REDACT"), default=True),
            mcp_require_local_inference=parse_bool_env(
                raw.get("MCP_REQUIRE_LOCAL_INFERENCE"), default=True,
            ),
        )

    @classmethod
    def from_runtime(cls) -> Settings:
        return cls.from_runtime_values(_runtime())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    warnings.warn(
        "get_settings() exposes a partial snapshot. Prefer get_active_rag_config() from "
        "local_rag.core.config_builder for the full RAGConfig view.",
        DeprecationWarning,
        stacklevel=2,
    )
    return Settings.from_runtime()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
