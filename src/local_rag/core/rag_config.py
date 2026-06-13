"""Frozen runtime configuration for local_rag framework."""

from __future__ import annotations

import dataclasses
from pathlib import Path


@dataclasses.dataclass(frozen=True)
class RetrievalConfig:
    preset: str = "recommended"
    vector_fetch_per_query: int = 10
    rerank_pool_multiplier: int = 4
    rrf_k: int = 60
    rrf_weight_dense: float = 1.0
    rrf_weight_sparse: float = 1.0
    query_variant_mode: str = "smart"
    query_long_word_threshold: int = 12
    query_variant_max: int = 6
    rescue_mode: str = "auto"
    confidence_threshold: float = 0.45
    confidence_margin: float = 0.05
    rescue_topn_multiplier: int = 2
    rescue_variant_mode: str = "smart"
    no_match_forensics_mode: str = "auto"
    log_no_match_top_k: int = 5
    log_no_match_snippet_chars: int = 200
    rerank_instruction: str = "Retrieve the most relevant passage for the given question."
    reranker_max_concurrent: int = 1
    query_routing_mode: str = "auto"
    multi_hop_mode: str = "auto"
    multi_hop_max_subqueries: int = 3
    query_cache_mode: str = "auto"


@dataclasses.dataclass(frozen=True)
class IngestConfig:
    batch_size: int = 32
    parse_workers: int = 2
    chunk_size_tokens: int = 512
    chunk_overlap_tokens: int = 64
    min_chunk_chars: int = 40
    tabular_min_chars: int = 20
    parent_child_rollup: bool = True
    parent_text_max_chars: int = 8000
    pdf_table_mode: str = "auto"
    excel_markdown_mode: str = "tabular"
    excel_flatten_merges: bool = True
    anchor_column: str | None = None
    anchor_column_index: int = 0
    tabular_matrix_threshold: float = 0.5
    tabular_transposed_threshold: float = 0.5
    tabular_pivot_threshold: float = 0.5
    tabular_min_shape_confidence: float = 0.5
    tabular_group_summary_max_rows: int = 20
    tabular_sheet_overrides: dict[str, dict[str, object]] = dataclasses.field(default_factory=dict)
    tabular_file_overrides: dict[str, dict[str, object]] = dataclasses.field(default_factory=dict)
    quarantine_suspicious: bool = True
    enrich_metadata: bool = False
    corpus_tags: dict[str, str] = dataclasses.field(default_factory=dict)
    full_bm25_rebuild: bool = False
    bm25_incremental_max_delta: int = 2000
    legacy_basename_source_keys: bool = False
    reject_chunks_without_hash: bool = True
    max_chunk_embed_tokens: int = 0
    backfill_collection_embedding_model: bool = True
    content_hash_excludes_source_prefix: bool = False
    chunker_mode: str = "auto"
    ingest_queue_mode: str = "auto"


@dataclasses.dataclass(frozen=True)
class ModelConfig:
    embedding_model: str = ""
    reranker_model: str = ""
    embedding_query_family: str = "bge"
    embedding_inference_provider: str = "model_server"
    reranker_inference_provider: str = "model_server"
    jina_api_key: str = ""
    cohere_api_key: str = ""
    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_max_output_tokens: int = 8192
    grounding_check_mode: str = "auto"


@dataclasses.dataclass(frozen=True)
class StorageConfig:
    project_root: Path
    log_dir: Path
    vector_db_path: Path
    knowledge_base_path: Path
    collection_name: str = "smartd_kb"
    db_encryption_key: str = ""
    hf_offline: bool = False
    chroma_tenant: str | None = None
    chroma_database: str | None = None
    bm25_path: Path | None = None

    def active_bm25_path(self, project_root: Path) -> Path:
        if self.bm25_path is not None:
            path = self.bm25_path
            if path.is_absolute():
                return path
            return project_root / path
        path = self.vector_db_path
        if path.is_absolute():
            return path
        return project_root / path


@dataclasses.dataclass(frozen=True)
class SecurityConfig:
    mcp_require_local_inference: bool = True
    mcp_log_redact: bool = True
    retrieval_audit_mode: str = "on"


@dataclasses.dataclass(frozen=True)
class RAGConfig:
    retrieval: RetrievalConfig
    ingest: IngestConfig
    models: ModelConfig
    storage: StorageConfig
    security: SecurityConfig = dataclasses.field(default_factory=SecurityConfig)

    def active_vector_db_path(self) -> Path:
        path = self.storage.vector_db_path
        if path.is_absolute():
            return path
        return self.storage.project_root / path

    def active_collection_name(self) -> str:
        return self.storage.collection_name or "smartd_kb"

    def active_tenant(self) -> str | None:
        tenant = (self.storage.chroma_tenant or "").strip()
        return tenant or None

    def active_database(self) -> str | None:
        database = (self.storage.chroma_database or "").strip()
        return database or None

    def active_bm25_path(self) -> Path:
        return self.storage.active_bm25_path(self.storage.project_root)
