"""Build frozen RAGConfig from merged runtime string maps."""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager
import dataclasses
import json
from pathlib import Path
from typing import Any, Mapping

from local_rag.ingest.corpus_tags import parse_corpus_tags_json
from local_rag.logger import log

from local_rag.core.rag_config import (
    IngestConfig,
    ModelConfig,
    RAGConfig,
    RetrievalConfig,
    SecurityConfig,
    StorageConfig,
)
from local_rag.core.config_registry import RUNTIME_CONFIG_KEYS
from local_rag.inference.providers import normalize_inference_provider
from local_rag.runtime_config.parse import (
    parse_bool_env,
    parse_positive_float_env,
    parse_positive_int_env,
)

_active: RAGConfig | None = None
_scoped_active: contextvars.ContextVar[RAGConfig | None] = contextvars.ContextVar(
    "scoped_active_rag_config",
    default=None,
)


@contextmanager
def scoped_rag_config(cfg: RAGConfig) -> Iterator[RAGConfig]:
    """Bind a RAGConfig strictly to the current thread/task without clobbering global _active."""
    token = _scoped_active.set(cfg)
    try:
        yield cfg
    finally:
        _scoped_active.reset(token)

_CONFIG_ATTR_MAP: dict[str, str] = {
    "EMBEDDING_MODEL": "models.embedding_model",
    "RERANKER_MODEL": "models.reranker_model",
    "COLLECTION_NAME": "storage.collection_name",
    "VECTOR_FETCH_PER_QUERY": "retrieval.vector_fetch_per_query",
    "RETRIEVAL_CONFIDENCE_THRESHOLD": "retrieval.confidence_threshold",
    "INGEST_CHUNK_SIZE_TOKENS": "ingest.chunk_size_tokens",
}


def _parse_adaptive_mode(
    values: Mapping[str, str],
    *,
    mode_key: str,
    legacy_key: str,
    default: str = "auto",
) -> str:
    from local_rag.retrieval.adaptive_policy import parse_adaptive_mode_env

    return parse_adaptive_mode_env(
        values.get(mode_key),
        values.get(legacy_key),
        default=default,
    )


def _parse_chunker_mode(values: Mapping[str, str]) -> str:
    from local_rag.retrieval.adaptive_policy import resolve_mode

    raw = _s(values, "INGEST_CHUNKER_MODE", "auto").lower()
    if raw in {"recursive", "semantic", "auto"}:
        return raw
    return resolve_mode(raw, default="auto")


def _s(values: Mapping[str, str], key: str, default: str = "") -> str:
    return str(values.get(key, default)).strip()


def _parse_json_object_env(values: Mapping[str, str], key: str) -> dict[str, object]:
    raw = _s(values, key).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        log.warning("Config env var JSON parse failed key=%s: %s", key, exc)
        return {}
    return parsed if isinstance(parsed, dict) else {}


def from_values(values: Mapping[str, str], project_root: Path) -> RAGConfig:
    """Parse merged env/manifest strings into ``RAGConfig``."""
    from local_rag.inference.retrieval_tuning import apply_preset_to_updates

    preset_id = _s(values, "RETRIEVAL_PRESET", "recommended").lower()
    values = {**apply_preset_to_updates(preset_id), **dict(values)}
    root = project_root.resolve()
    chunk_size = parse_positive_int_env(
        "INGEST_CHUNK_SIZE_TOKENS", values.get("INGEST_CHUNK_SIZE_TOKENS"), 512,
    )
    chunk_size = min(32768, max(16, chunk_size))
    overlap = parse_positive_int_env(
        "INGEST_CHUNK_OVERLAP_TOKENS", values.get("INGEST_CHUNK_OVERLAP_TOKENS"), 64,
    )
    if overlap >= chunk_size:
        overlap = max(0, chunk_size - 1)
    anchor = _s(values, "INGEST_ANCHOR_COLUMN")
    excel_mode = _s(values, "INGEST_EXCEL_MARKDOWN_MODE", "tabular").lower()
    if excel_mode not in ("tabular", "pandas_gfm", "markitdown"):
        excel_mode = "tabular"
    pdf_mode = _s(values, "INGEST_PDF_TABLE_MODE", "auto").lower()
    if pdf_mode not in ("auto", "markitdown_only"):
        pdf_mode = "auto"
    try:
        anchor_idx = int(_s(values, "INGEST_ANCHOR_COLUMN_INDEX", "0"))
    except ValueError:
        anchor_idx = 0
    parent_cap = min(
        32_000,
        max(
            512,
            parse_positive_int_env(
                "INGEST_PARENT_TEXT_MAX_CHARS",
                values.get("INGEST_PARENT_TEXT_MAX_CHARS"),
                8000,
            ),
        ),
    )
    bm25_raw = _s(values, "BM25_PATH")
    bm25_path = Path(bm25_raw) if bm25_raw else None
    tenant_raw = _s(values, "CHROMA_TENANT")
    database_raw = _s(values, "CHROMA_DATABASE")
    storage = StorageConfig(
        project_root=root,
        log_dir=root / _s(values, "LOG_DIR", "logs"),
        vector_db_path=Path(_s(values, "VECTOR_DB_PATH", "vector_db")),
        knowledge_base_path=Path(_s(values, "KNOWLEDGE_BASE_PATH", "knowledge_base")),
        collection_name=_s(values, "COLLECTION_NAME", "smartd_kb"),
        db_encryption_key=_s(values, "SMARTD_DB_ENCRYPTION_KEY"),
        hf_offline=parse_bool_env(values.get("HF_OFFLINE"), default=False),
        chroma_tenant=tenant_raw or None,
        chroma_database=database_raw or None,
        bm25_path=bm25_path,
    )
    family_raw = _s(values, "EMBEDDING_QUERY_FAMILY") or _s(values, "LOCAL_EMBEDDING_FAMILY", "bge")
    models = ModelConfig(
        embedding_model=_s(values, "EMBEDDING_MODEL"),
        reranker_model=_s(values, "RERANKER_MODEL"),
        embedding_query_family=family_raw.lower(),
        embedding_inference_provider=normalize_inference_provider(
            _s(values, "EMBEDDING_INFERENCE_PROVIDER", "model_server")
        ),
        reranker_inference_provider=normalize_inference_provider(
            _s(values, "RERANKER_INFERENCE_PROVIDER", "model_server")
        ),
        jina_api_key=_s(values, "JINA_API_KEY"),
        cohere_api_key=_s(values, "COHERE_API_KEY"),
        llm_provider=_s(values, "LLM_PROVIDER"),
        llm_api_key=_s(values, "LLM_API_KEY"),
        llm_model=_s(values, "LLM_MODEL"),
        llm_base_url=_s(values, "LLM_BASE_URL"),
        llm_max_output_tokens=parse_positive_int_env(
            "LLM_MAX_OUTPUT_TOKENS", values.get("LLM_MAX_OUTPUT_TOKENS"), 8192,
        ),
        grounding_check_mode=_parse_adaptive_mode(
            values,
            mode_key="GROUNDING_CHECK_MODE",
            legacy_key="GROUNDING_CHECK_ENABLED",
        ),
    )
    retrieval = RetrievalConfig(
        preset=_s(values, "RETRIEVAL_PRESET", "recommended").lower(),
        vector_fetch_per_query=parse_positive_int_env(
            "VECTOR_FETCH_PER_QUERY", values.get("VECTOR_FETCH_PER_QUERY"), 10,
        ),
        rerank_pool_multiplier=parse_positive_int_env(
            "RERANK_POOL_MULTIPLIER", values.get("RERANK_POOL_MULTIPLIER"), 4,
        ),
        rrf_k=parse_positive_int_env("RRF_K", values.get("RRF_K"), 60),
        rrf_weight_dense=parse_positive_float_env(
            "RRF_WEIGHT_DENSE", values.get("RRF_WEIGHT_DENSE"), 1.0,
        ),
        rrf_weight_sparse=parse_positive_float_env(
            "RRF_WEIGHT_SPARSE", values.get("RRF_WEIGHT_SPARSE"), 1.0,
        ),
        query_variant_mode=_s(values, "QUERY_VARIANT_MODE", "smart").lower(),
        query_long_word_threshold=parse_positive_int_env(
            "QUERY_LONG_WORD_THRESHOLD", values.get("QUERY_LONG_WORD_THRESHOLD"), 12,
        ),
        query_variant_max=min(
            12,
            max(2, parse_positive_int_env("QUERY_VARIANT_MAX", values.get("QUERY_VARIANT_MAX"), 6)),
        ),
        rescue_mode=_parse_adaptive_mode(
            values,
            mode_key="RESCUE_MODE",
            legacy_key="RETRIEVAL_ENABLE_RESCUE",
            default="auto",
        ),
        confidence_threshold=parse_positive_float_env(
            "RETRIEVAL_CONFIDENCE_THRESHOLD",
            values.get("RETRIEVAL_CONFIDENCE_THRESHOLD"),
            0.45,
        ),
        confidence_margin=parse_positive_float_env(
            "RETRIEVAL_CONFIDENCE_MARGIN",
            values.get("RETRIEVAL_CONFIDENCE_MARGIN"),
            0.05,
        ),
        rescue_topn_multiplier=parse_positive_int_env(
            "RETRIEVAL_RESCUE_TOPN_MULTIPLIER",
            values.get("RETRIEVAL_RESCUE_TOPN_MULTIPLIER"),
            2,
        ),
        rescue_variant_mode=_s(values, "RETRIEVAL_RESCUE_VARIANT_MODE", "smart").lower(),
        no_match_forensics_mode=_parse_adaptive_mode(
            values,
            mode_key="NO_MATCH_FORENSICS_MODE",
            legacy_key="RETRIEVAL_LOG_NO_MATCH_CANDIDATES",
            default="auto",
        ),
        log_no_match_top_k=min(
            15,
            max(
                1,
                parse_positive_int_env(
                    "RETRIEVAL_LOG_NO_MATCH_TOP_K",
                    values.get("RETRIEVAL_LOG_NO_MATCH_TOP_K"),
                    5,
                ),
            ),
        ),
        log_no_match_snippet_chars=min(
            2000,
            max(
                40,
                parse_positive_int_env(
                    "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS",
                    values.get("RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS"),
                    200,
                ),
            ),
        ),
        rerank_instruction=_s(
            values,
            "RERANK_INSTRUCTION",
            "Retrieve the most relevant passage for the given question.",
        ),
        reranker_max_concurrent=parse_positive_int_env(
            "RERANKER_MAX_CONCURRENT", values.get("RERANKER_MAX_CONCURRENT"), 1,
        ),
        query_routing_mode=_parse_adaptive_mode(
            values,
            mode_key="QUERY_ROUTING_MODE",
            legacy_key="QUERY_ROUTING_ENABLED",
        ),
        multi_hop_mode=_parse_adaptive_mode(
            values,
            mode_key="MULTI_HOP_MODE",
            legacy_key="MULTI_HOP_ENABLED",
        ),
        multi_hop_max_subqueries=min(
            8,
            max(
                2,
                parse_positive_int_env(
                    "MULTI_HOP_MAX_SUBQUERIES",
                    values.get("MULTI_HOP_MAX_SUBQUERIES"),
                    3,
                ),
            ),
        ),
        query_cache_mode=_parse_adaptive_mode(
            values,
            mode_key="QUERY_CACHE_MODE",
            legacy_key="QUERY_CACHE_ENABLED",
        ),
    )
    ingest = IngestConfig(
        batch_size=parse_positive_int_env("INGEST_BATCH_SIZE", values.get("INGEST_BATCH_SIZE"), 32),
        parse_workers=parse_positive_int_env(
            "INGEST_PARSE_WORKERS", values.get("INGEST_PARSE_WORKERS"), 2,
        ),
        chunk_size_tokens=chunk_size,
        chunk_overlap_tokens=overlap,
        min_chunk_chars=parse_positive_int_env(
            "INGEST_MIN_CHUNK_CHARS", values.get("INGEST_MIN_CHUNK_CHARS"), 40,
        ),
        tabular_min_chars=parse_positive_int_env(
            "INGEST_TABULAR_MIN_CHUNK_CHARS",
            values.get("INGEST_TABULAR_MIN_CHUNK_CHARS"),
            20,
        ),
        parent_child_rollup=parse_bool_env(values.get("INGEST_PARENT_CHILD_ROLLUP"), default=True),
        parent_text_max_chars=parent_cap,
        pdf_table_mode=pdf_mode,
        excel_markdown_mode=excel_mode,
        excel_flatten_merges=parse_bool_env(
            values.get("INGEST_EXCEL_FLATTEN_MERGES"), default=True,
        ),
        anchor_column=anchor or None,
        anchor_column_index=anchor_idx,
        tabular_matrix_threshold=parse_positive_float_env(
            "INGEST_TABULAR_MATRIX_THRESHOLD",
            values.get("INGEST_TABULAR_MATRIX_THRESHOLD"),
            0.5,
        ),
        tabular_transposed_threshold=parse_positive_float_env(
            "INGEST_TABULAR_TRANSPOSED_THRESHOLD",
            values.get("INGEST_TABULAR_TRANSPOSED_THRESHOLD"),
            0.5,
        ),
        tabular_pivot_threshold=parse_positive_float_env(
            "INGEST_TABULAR_PIVOT_THRESHOLD",
            values.get("INGEST_TABULAR_PIVOT_THRESHOLD"),
            0.5,
        ),
        tabular_min_shape_confidence=parse_positive_float_env(
            "INGEST_TABULAR_MIN_SHAPE_CONFIDENCE",
            values.get("INGEST_TABULAR_MIN_SHAPE_CONFIDENCE"),
            0.5,
        ),
        tabular_group_summary_max_rows=parse_positive_int_env(
            "INGEST_TABULAR_GROUP_SUMMARY_MAX_ROWS",
            values.get("INGEST_TABULAR_GROUP_SUMMARY_MAX_ROWS"),
            20,
        ),
        tabular_sheet_overrides=_parse_json_object_env(values, "INGEST_TABULAR_SHEET_OVERRIDES"),
        tabular_file_overrides=_parse_json_object_env(values, "INGEST_TABULAR_FILE_OVERRIDES"),
        quarantine_suspicious=parse_bool_env(
            values.get("INGEST_QUARANTINE_SUSPICIOUS"), default=True,
        ),
        enrich_metadata=parse_bool_env(values.get("INGEST_ENRICH_METADATA"), default=False),
        corpus_tags=parse_corpus_tags_json(_s(values, "INGEST_CORPUS_TAGS")),
        full_bm25_rebuild=parse_bool_env(values.get("INGEST_FULL_BM25_REBUILD"), default=False),
        bm25_incremental_max_delta=parse_positive_int_env(
            "INGEST_BM25_INCREMENTAL_MAX_DELTA",
            values.get("INGEST_BM25_INCREMENTAL_MAX_DELTA"),
            2000,
        ),
        legacy_basename_source_keys=parse_bool_env(
            values.get("INGEST_LEGACY_BASENAME_SOURCE_KEYS"), default=False,
        ),
        reject_chunks_without_hash=parse_bool_env(
            values.get("INGEST_REJECT_CHUNKS_WITHOUT_HASH"), default=True,
        ),
        max_chunk_embed_tokens=parse_positive_int_env(
            "INGEST_MAX_CHUNK_EMBED_TOKENS",
            values.get("INGEST_MAX_CHUNK_EMBED_TOKENS"),
            chunk_size,
        ),
        backfill_collection_embedding_model=parse_bool_env(
            values.get("INGEST_BACKFILL_COLLECTION_EMBEDDING_MODEL"), default=True,
        ),
        content_hash_excludes_source_prefix=parse_bool_env(
            values.get("INGEST_CONTENT_HASH_EXCLUDES_SOURCE_PREFIX"), default=False,
        ),
        chunker_mode=_parse_chunker_mode(values),
        ingest_queue_mode=_parse_adaptive_mode(
            values,
            mode_key="INGEST_QUEUE_MODE",
            legacy_key="INGEST_QUEUE_ENABLED",
            default="auto",
        ),
    )
    security = SecurityConfig(
        mcp_require_local_inference=parse_bool_env(
            values.get("MCP_REQUIRE_LOCAL_INFERENCE"), default=True,
        ),
        mcp_log_redact=parse_bool_env(values.get("MCP_LOG_REDACT"), default=True),
        retrieval_audit_mode=_parse_adaptive_mode(
            values,
            mode_key="RETRIEVAL_AUDIT_MODE",
            legacy_key="RETRIEVAL_AUDIT_ENABLED",
            default="on",
        ),
    )
    return RAGConfig(
        retrieval=retrieval,
        ingest=ingest,
        models=models,
        storage=storage,
        security=security,
    )


def from_env() -> RAGConfig:
    from local_rag.runtime_config.resolver import build_effective_values, resolved_project_root

    values = build_effective_values()
    return from_values(values, resolved_project_root(values))


def from_snapshot(snapshot: Any) -> RAGConfig:
    from local_rag.runtime_config.resolver import resolved_project_root
    from local_rag.runtime_config.snapshot import RuntimeSnapshot
    if not isinstance(snapshot, RuntimeSnapshot):
        raise TypeError("snapshot must be RuntimeSnapshot")
    values = dict(snapshot.values)
    return from_values(values, resolved_project_root(values))


def from_manifest(manifest: dict[str, Any]) -> RAGConfig:
    from local_rag.runtime_config.snapshot import RuntimeSnapshot
    return from_snapshot(RuntimeSnapshot.from_manifest(manifest))


def set_active_rag_config(cfg: RAGConfig | None) -> None:
    global _active
    _active = cfg
    try:
        from local_rag.ingest.source_key import reset_source_lookup_config_cache

        reset_source_lookup_config_cache()
    except Exception:
        pass


def clear_active_rag_config() -> None:
    set_active_rag_config(None)


def peek_scoped_rag_config() -> RAGConfig | None:
    """Return the thread/task-scoped RAGConfig (ContextVar only)."""
    return _scoped_active.get()


def peek_active_rag_config() -> RAGConfig | None:
    """Return the active config without building one (safe during config reload)."""
    scoped = _scoped_active.get()
    if scoped is not None:
        return scoped
    return _active


def get_active_rag_config() -> RAGConfig:
    scoped = _scoped_active.get()
    if scoped is not None:
        return scoped
    if _active is not None:
        return _active
    cfg = from_env()
    apply_config_to_module(cfg)
    return cfg


def refresh_active_rag_config() -> RAGConfig:
    from local_rag.runtime_config.resolver import get_runtime_config, resolved_project_root

    values = get_runtime_config()
    cfg = from_values(values, resolved_project_root(values))
    set_active_rag_config(cfg)
    apply_config_to_module(cfg)
    return cfg


def _config_attr_lookup(cfg: RAGConfig) -> dict[str, Any]:
    return {
        "HF_OFFLINE": cfg.storage.hf_offline,
        "LOG_DIR": cfg.storage.log_dir,
        "VECTOR_DB_PATH": cfg.storage.vector_db_path,
        "KNOWLEDGE_BASE_PATH": cfg.storage.knowledge_base_path,
        "COLLECTION_NAME": cfg.storage.collection_name,
        "EMBEDDING_MODEL": cfg.models.embedding_model,
        "RERANKER_MODEL": cfg.models.reranker_model,
        "RETRIEVAL_PRESET": cfg.retrieval.preset,
        "EMBEDDING_QUERY_FAMILY": cfg.models.embedding_query_family,
        "VECTOR_FETCH_PER_QUERY": cfg.retrieval.vector_fetch_per_query,
        "RERANK_POOL_MULTIPLIER": cfg.retrieval.rerank_pool_multiplier,
        "RRF_K": cfg.retrieval.rrf_k,
        "RRF_WEIGHT_DENSE": cfg.retrieval.rrf_weight_dense,
        "RRF_WEIGHT_SPARSE": cfg.retrieval.rrf_weight_sparse,
        "QUERY_VARIANT_MODE": cfg.retrieval.query_variant_mode,
        "QUERY_LONG_WORD_THRESHOLD": cfg.retrieval.query_long_word_threshold,
        "QUERY_VARIANT_MAX": cfg.retrieval.query_variant_max,
        "RETRIEVAL_ENABLE_RESCUE": cfg.retrieval.rescue_mode == "on",
        "RESCUE_MODE": cfg.retrieval.rescue_mode,
        "RETRIEVAL_CONFIDENCE_THRESHOLD": cfg.retrieval.confidence_threshold,
        "RETRIEVAL_CONFIDENCE_MARGIN": cfg.retrieval.confidence_margin,
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER": cfg.retrieval.rescue_topn_multiplier,
        "RETRIEVAL_RESCUE_VARIANT_MODE": cfg.retrieval.rescue_variant_mode,
        "RETRIEVAL_LOG_NO_MATCH_CANDIDATES": cfg.retrieval.no_match_forensics_mode == "on",
        "NO_MATCH_FORENSICS_MODE": cfg.retrieval.no_match_forensics_mode,
        "RETRIEVAL_LOG_NO_MATCH_TOP_K": cfg.retrieval.log_no_match_top_k,
        "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS": cfg.retrieval.log_no_match_snippet_chars,
        "RERANKER_MAX_CONCURRENT": cfg.retrieval.reranker_max_concurrent,
        "QUERY_ROUTING_ENABLED": cfg.retrieval.query_routing_mode == "on",
        "QUERY_ROUTING_MODE": cfg.retrieval.query_routing_mode,
        "MULTI_HOP_ENABLED": cfg.retrieval.multi_hop_mode == "on",
        "MULTI_HOP_MODE": cfg.retrieval.multi_hop_mode,
        "MULTI_HOP_MAX_SUBQUERIES": cfg.retrieval.multi_hop_max_subqueries,
        "QUERY_CACHE_ENABLED": cfg.retrieval.query_cache_mode == "on",
        "QUERY_CACHE_MODE": cfg.retrieval.query_cache_mode,
        "GROUNDING_CHECK_ENABLED": cfg.models.grounding_check_mode == "on",
        "GROUNDING_CHECK_MODE": cfg.models.grounding_check_mode,
        "INGEST_BATCH_SIZE": cfg.ingest.batch_size,
        "INGEST_PARSE_WORKERS": cfg.ingest.parse_workers,
        "INGEST_EXCEL_MARKDOWN_MODE": cfg.ingest.excel_markdown_mode,
        "INGEST_EXCEL_FLATTEN_MERGES": cfg.ingest.excel_flatten_merges,
        "INGEST_ANCHOR_COLUMN": cfg.ingest.anchor_column,
        "INGEST_ANCHOR_COLUMN_INDEX": cfg.ingest.anchor_column_index,
        "RERANK_INSTRUCTION": cfg.retrieval.rerank_instruction,
        "SMARTD_DB_ENCRYPTION_KEY": cfg.storage.db_encryption_key,
        "MCP_REQUIRE_LOCAL_INFERENCE": cfg.security.mcp_require_local_inference,
        "RETRIEVAL_AUDIT_ENABLED": cfg.security.retrieval_audit_mode == "on",
        "RETRIEVAL_AUDIT_MODE": cfg.security.retrieval_audit_mode,
        "INGEST_QUEUE_ENABLED": cfg.ingest.ingest_queue_mode == "on",
        "INGEST_QUEUE_MODE": cfg.ingest.ingest_queue_mode,
        "INGEST_QUARANTINE_SUSPICIOUS": cfg.ingest.quarantine_suspicious,
        "MCP_LOG_REDACT": cfg.security.mcp_log_redact,
        "EMBEDDING_INFERENCE_PROVIDER": cfg.models.embedding_inference_provider,
        "RERANKER_INFERENCE_PROVIDER": cfg.models.reranker_inference_provider,
        "JINA_API_KEY": cfg.models.jina_api_key,
        "COHERE_API_KEY": cfg.models.cohere_api_key,
        "LLM_PROVIDER": cfg.models.llm_provider,
        "LLM_API_KEY": cfg.models.llm_api_key,
        "LLM_MODEL": cfg.models.llm_model,
        "LLM_BASE_URL": cfg.models.llm_base_url,
        "LLM_MAX_OUTPUT_TOKENS": cfg.models.llm_max_output_tokens,
        "INGEST_CHUNK_SIZE_TOKENS": cfg.ingest.chunk_size_tokens,
        "INGEST_CHUNK_OVERLAP_TOKENS": cfg.ingest.chunk_overlap_tokens,
        "INGEST_MIN_CHUNK_CHARS": cfg.ingest.min_chunk_chars,
        "INGEST_TABULAR_MIN_CHUNK_CHARS": cfg.ingest.tabular_min_chars,
        "INGEST_TABULAR_MATRIX_THRESHOLD": cfg.ingest.tabular_matrix_threshold,
        "INGEST_TABULAR_TRANSPOSED_THRESHOLD": cfg.ingest.tabular_transposed_threshold,
        "INGEST_TABULAR_PIVOT_THRESHOLD": cfg.ingest.tabular_pivot_threshold,
        "INGEST_TABULAR_MIN_SHAPE_CONFIDENCE": cfg.ingest.tabular_min_shape_confidence,
        "INGEST_TABULAR_GROUP_SUMMARY_MAX_ROWS": cfg.ingest.tabular_group_summary_max_rows,
        "INGEST_TABULAR_SHEET_OVERRIDES": (
            json.dumps(cfg.ingest.tabular_sheet_overrides, ensure_ascii=False)
            if cfg.ingest.tabular_sheet_overrides
            else ""
        ),
        "INGEST_TABULAR_FILE_OVERRIDES": (
            json.dumps(cfg.ingest.tabular_file_overrides, ensure_ascii=False)
            if cfg.ingest.tabular_file_overrides
            else ""
        ),
        "INGEST_PARENT_CHILD_ROLLUP": cfg.ingest.parent_child_rollup,
        "INGEST_PARENT_TEXT_MAX_CHARS": cfg.ingest.parent_text_max_chars,
        "INGEST_PDF_TABLE_MODE": cfg.ingest.pdf_table_mode,
        "INGEST_ENRICH_METADATA": cfg.ingest.enrich_metadata,
        "INGEST_CORPUS_TAGS": (
            json.dumps(cfg.ingest.corpus_tags, ensure_ascii=False)
            if cfg.ingest.corpus_tags
            else ""
        ),
        "INGEST_CHUNKER_MODE": cfg.ingest.chunker_mode,
        "PROJECT_ROOT": cfg.storage.project_root,
    }


def apply_config_to_module(cfg: RAGConfig | None = None) -> None:
    """Sync legacy ``local_rag.config`` module attributes from active ``RAGConfig``."""
    import local_rag.config as config_mod
    active = cfg or get_active_rag_config()
    set_active_rag_config(active)
    lookup = _config_attr_lookup(active)
    mod_dict = vars(config_mod)
    for key in RUNTIME_CONFIG_KEYS:
        if key in lookup:
            # Write __dict__ directly so config.__setattr__ does not emit DeprecationWarning.
            mod_dict[key] = lookup[key]


def activate_context_config(ctx: object) -> RAGConfig:
    """Apply ``RAGContext.config`` to active RAGConfig and the config module shim."""
    from local_rag.core.context import RAGContext
    if not isinstance(ctx, RAGContext):
        raise TypeError("ctx must be RAGContext")
    set_active_rag_config(ctx.config)
    apply_config_to_module(ctx.config)
    return ctx.config


def _config_to_plain(cfg: RAGConfig) -> dict[str, Any]:
    """Serialize RAGConfig to a picklable dict for worker processes."""
    storage = cfg.storage
    return {
        "retrieval": dataclasses.asdict(cfg.retrieval),
        "ingest": dataclasses.asdict(cfg.ingest),
        "models": dataclasses.asdict(cfg.models),
        "storage": {
            "project_root": str(storage.project_root),
            "log_dir": str(storage.log_dir),
            "vector_db_path": str(storage.vector_db_path),
            "knowledge_base_path": str(storage.knowledge_base_path),
            "collection_name": storage.collection_name,
            "db_encryption_key": storage.db_encryption_key,
            "hf_offline": storage.hf_offline,
        },
        "security": dataclasses.asdict(cfg.security),
    }


def config_to_worker_dict(cfg: RAGConfig | None = None) -> dict[str, Any]:
    """Export active config for ProcessPoolExecutor initializer."""
    active = cfg or get_active_rag_config()
    return _config_to_plain(active)


def config_from_worker_dict(data: dict[str, Any]) -> RAGConfig:
    """Restore RAGConfig in a worker process."""
    storage_raw = data["storage"]
    storage = StorageConfig(
        project_root=Path(storage_raw["project_root"]),
        log_dir=Path(storage_raw["log_dir"]),
        vector_db_path=Path(storage_raw["vector_db_path"]),
        knowledge_base_path=Path(storage_raw["knowledge_base_path"]),
        collection_name=storage_raw.get("collection_name", "smartd_kb"),
        db_encryption_key=storage_raw.get("db_encryption_key", ""),
        hf_offline=bool(storage_raw.get("hf_offline", False)),
    )
    cfg = RAGConfig(
        retrieval=RetrievalConfig(**data["retrieval"]),
        ingest=IngestConfig(**data["ingest"]),
        models=ModelConfig(**data["models"]),
        storage=storage,
        security=SecurityConfig(**data["security"]),
    )
    set_active_rag_config(cfg)
    apply_config_to_module(cfg)
    return cfg


class RAGConfigBuilder:
    """Build frozen config from env, snapshot, or manifest."""

    from_env = staticmethod(from_env)
    from_values = staticmethod(from_values)
    from_snapshot = staticmethod(from_snapshot)
    from_manifest = staticmethod(from_manifest)


def resolve_config_attr(name: str) -> Any:
    """Map legacy ``config.EMBEDDING_MODEL`` names to ``RAGConfig`` fields."""
    lookup = _config_attr_lookup(get_active_rag_config())
    if name not in lookup:
        raise AttributeError(f"module 'local_rag.config' has no attribute {name!r}")
    return lookup[name]
