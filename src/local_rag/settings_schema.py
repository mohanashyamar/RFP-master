"""
Single source of truth for UI-editable env keys and string defaults.

Model ids and server URLs come from models/search_stacks.json and models/*.json —
not from .env example templates.
"""

from __future__ import annotations

ALLOWED_CONFIG_KEYS: frozenset[str] = frozenset({
    "RETRIEVAL_PRESET",
    "EMBEDDING_MODEL", "RERANKER_MODEL",
    "EMBEDDING_QUERY_FAMILY",
    "LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS",
    "INGEST_CHUNK_SIZE_TOKENS", "INGEST_CHUNK_OVERLAP_TOKENS", "INGEST_MIN_CHUNK_CHARS",
    "INGEST_CORPUS_TAGS", "INGEST_ENRICH_METADATA", "INGEST_PDF_TABLE_MODE", "INGEST_EXCEL_MARKDOWN_MODE",
    "VECTOR_FETCH_PER_QUERY", "RERANK_POOL_MULTIPLIER",
    "RRF_K", "RRF_WEIGHT_DENSE", "RRF_WEIGHT_SPARSE",
    "QUERY_VARIANT_MODE",
    "QUERY_LONG_WORD_THRESHOLD",
    "QUERY_VARIANT_MAX",
    "RETRIEVAL_ENABLE_RESCUE", "RETRIEVAL_CONFIDENCE_THRESHOLD",
    "RETRIEVAL_CONFIDENCE_MARGIN",
    "RETRIEVAL_RESCUE_TOPN_MULTIPLIER", "RETRIEVAL_RESCUE_VARIANT_MODE",
    "RETRIEVAL_LOG_NO_MATCH_CANDIDATES", "RETRIEVAL_LOG_NO_MATCH_TOP_K",
    "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS",
    "RERANK_INSTRUCTION",
    "RERANKER_MAX_CONCURRENT",
    "INGEST_BATCH_SIZE", "INGEST_PARSE_WORKERS",
    "COLLECTION_NAME",
    "CHROMA_TENANT",
    "CHROMA_DATABASE",
    "BM25_PATH",
    "MCP_LOG_REDACT",
    "MCP_REQUIRE_LOCAL_INFERENCE",
    "SMARTD_DB_ENCRYPTION_KEY",
    "RETRIEVAL_AUDIT_ENABLED",
})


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


def _build_builtin_defaults() -> dict[str, str]:
    model_defaults = _model_defaults_from_search_stacks()
    return {
        "RETRIEVAL_PRESET": "recommended",
        **model_defaults,
        "LLM_PROVIDER": "",
        "LLM_API_KEY": "",
        "LLM_MODEL": "",
        "LLM_BASE_URL": "",
        "LLM_MAX_OUTPUT_TOKENS": "8192",
        "INGEST_MIN_CHUNK_CHARS": "40",
        "INGEST_CORPUS_TAGS": "",
        "INGEST_ENRICH_METADATA": "false",
        "INGEST_PDF_TABLE_MODE": "auto",
        "INGEST_EXCEL_MARKDOWN_MODE": "tabular",
        "VECTOR_FETCH_PER_QUERY": "10",
        "RERANK_POOL_MULTIPLIER": "4",
        "RRF_K": "60",
        "RRF_WEIGHT_DENSE": "1.0",
        "RRF_WEIGHT_SPARSE": "1.0",
        "QUERY_VARIANT_MODE": "smart",
        "QUERY_LONG_WORD_THRESHOLD": "12",
        "QUERY_VARIANT_MAX": "6",
        "RETRIEVAL_ENABLE_RESCUE": "false",
        "RETRIEVAL_CONFIDENCE_THRESHOLD": "0.45",
        "RETRIEVAL_CONFIDENCE_MARGIN": "0.05",
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER": "2",
        "RETRIEVAL_RESCUE_VARIANT_MODE": "smart",
        "RETRIEVAL_LOG_NO_MATCH_CANDIDATES": "false",
        "RETRIEVAL_LOG_NO_MATCH_TOP_K": "5",
        "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS": "200",
        "RERANK_INSTRUCTION": "Retrieve the most relevant passage for the given question.",
        "RERANKER_MAX_CONCURRENT": "1",
        "INGEST_BATCH_SIZE": "32",
        "INGEST_PARSE_WORKERS": "2",
        "COLLECTION_NAME": "smartd_kb",
        "CHROMA_TENANT": "",
        "CHROMA_DATABASE": "",
        "BM25_PATH": "",
        "MCP_LOG_REDACT": "true",
        "MCP_REQUIRE_LOCAL_INFERENCE": "true",
        "SMARTD_DB_ENCRYPTION_KEY": "",
        "RETRIEVAL_AUDIT_ENABLED": "false",
    }


BUILTIN_DEFAULTS: dict[str, str] = _build_builtin_defaults()
