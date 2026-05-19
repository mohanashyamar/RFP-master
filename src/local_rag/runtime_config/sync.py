"""Apply merged string values to ``local_rag.config`` module attributes."""

from __future__ import annotations

import warnings
from pathlib import Path
from types import ModuleType

from local_rag.runtime_config.parse import (
    parse_bool_env,
    parse_positive_float_env,
    parse_positive_int_env,
)

_MAX_INGEST_CHUNK_TOKENS = 32768
_MIN_INGEST_CHUNK_TOKENS = 16


def _s(values: dict[str, str], key: str, default: str = "") -> str:
    return str(values.get(key, default)).strip()


def sync_config_module(mod: ModuleType, values: dict[str, str]) -> None:
    """Set typed attributes on local_rag.config from merged string map."""
    root = mod.PROJECT_ROOT
    mod.HF_OFFLINE = parse_bool_env(values.get("HF_OFFLINE"), default=False)
    mod.LOG_DIR = root / _s(values, "LOG_DIR", "logs")
    mod.VECTOR_DB_PATH = root / _s(values, "VECTOR_DB_PATH", "vector_db")
    mod.KNOWLEDGE_BASE_PATH = root / _s(values, "KNOWLEDGE_BASE_PATH", "knowledge_base")
    mod.COLLECTION_NAME = _s(values, "COLLECTION_NAME", "rfp_knowledge")
    mod.EMBEDDING_MODEL = _s(values, "EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    mod.RERANKER_MODEL = _s(values, "RERANKER_MODEL", "BAAI/bge-reranker-base")
    mod.RETRIEVAL_PRESET = _s(values, "RETRIEVAL_PRESET", "recommended").lower()
    mod.RERANKER_LOAD_IN_4BIT = parse_bool_env(values.get("RERANKER_LOAD_IN_4BIT"))
    mod.RERANKER_LOAD_IN_8BIT = parse_bool_env(values.get("RERANKER_LOAD_IN_8BIT"))
    mod.RERANKER_QUANT_TYPE = _s(values, "RERANKER_QUANT_TYPE", "nf4")
    mod.RERANKER_DEVICE_MAP = _s(values, "RERANKER_DEVICE_MAP", "auto")
    mod.LOCAL_EMBEDDING_FAMILY = _s(values, "LOCAL_EMBEDDING_FAMILY", "bge").lower()
    mod.LOCAL_RERANKER_BACKEND = _s(values, "LOCAL_RERANKER_BACKEND", "cross_encoder").lower()
    mod.VECTOR_FETCH_PER_QUERY = parse_positive_int_env(
        "VECTOR_FETCH_PER_QUERY", values.get("VECTOR_FETCH_PER_QUERY"), 10,
    )
    mod.RERANK_POOL_MULTIPLIER = parse_positive_int_env(
        "RERANK_POOL_MULTIPLIER", values.get("RERANK_POOL_MULTIPLIER"), 4,
    )
    mod.RRF_K = parse_positive_int_env("RRF_K", values.get("RRF_K"), 60)
    mod.RRF_WEIGHT_DENSE = parse_positive_float_env(
        "RRF_WEIGHT_DENSE", values.get("RRF_WEIGHT_DENSE"), 1.0,
    )
    mod.RRF_WEIGHT_SPARSE = parse_positive_float_env(
        "RRF_WEIGHT_SPARSE", values.get("RRF_WEIGHT_SPARSE"), 1.0,
    )
    mod.QUERY_VARIANT_MODE = _s(values, "QUERY_VARIANT_MODE", "smart").lower()
    mod.QUERY_LONG_WORD_THRESHOLD = parse_positive_int_env(
        "QUERY_LONG_WORD_THRESHOLD", values.get("QUERY_LONG_WORD_THRESHOLD"), 12,
    )
    mod.QUERY_VARIANT_MAX = min(
        12,
        max(2, parse_positive_int_env("QUERY_VARIANT_MAX", values.get("QUERY_VARIANT_MAX"), 6)),
    )
    mod.RETRIEVAL_ENABLE_RESCUE = parse_bool_env(values.get("RETRIEVAL_ENABLE_RESCUE"))
    mod.RETRIEVAL_CONFIDENCE_THRESHOLD = parse_positive_float_env(
        "RETRIEVAL_CONFIDENCE_THRESHOLD",
        values.get("RETRIEVAL_CONFIDENCE_THRESHOLD"),
        0.45,
    )
    mod.RETRIEVAL_CONFIDENCE_MARGIN = parse_positive_float_env(
        "RETRIEVAL_CONFIDENCE_MARGIN",
        values.get("RETRIEVAL_CONFIDENCE_MARGIN"),
        0.05,
    )
    mod.RETRIEVAL_RESCUE_TOPN_MULTIPLIER = parse_positive_int_env(
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER",
        values.get("RETRIEVAL_RESCUE_TOPN_MULTIPLIER"),
        2,
    )
    mod.RETRIEVAL_RESCUE_VARIANT_MODE = _s(
        values, "RETRIEVAL_RESCUE_VARIANT_MODE", "smart",
    ).lower()
    mod.RETRIEVAL_LOG_NO_MATCH_CANDIDATES = parse_bool_env(
        values.get("RETRIEVAL_LOG_NO_MATCH_CANDIDATES"),
    )
    mod.RETRIEVAL_LOG_NO_MATCH_TOP_K = min(
        15,
        max(1, parse_positive_int_env(
            "RETRIEVAL_LOG_NO_MATCH_TOP_K",
            values.get("RETRIEVAL_LOG_NO_MATCH_TOP_K"),
            5,
        )),
    )
    mod.RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS = min(
        2000,
        max(40, parse_positive_int_env(
            "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS",
            values.get("RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS"),
            200,
        )),
    )
    mod.RERANKER_MICRO_BATCH_SIZE = parse_positive_int_env(
        "RERANKER_MICRO_BATCH_SIZE", values.get("RERANKER_MICRO_BATCH_SIZE"), 8,
    )
    mod.RERANKER_MAX_CONCURRENT = parse_positive_int_env(
        "RERANKER_MAX_CONCURRENT", values.get("RERANKER_MAX_CONCURRENT"), 1,
    )
    mod.INGEST_BATCH_SIZE = parse_positive_int_env(
        "INGEST_BATCH_SIZE", values.get("INGEST_BATCH_SIZE"), 32,
    )
    mod.INGEST_PARSE_WORKERS = parse_positive_int_env(
        "INGEST_PARSE_WORKERS", values.get("INGEST_PARSE_WORKERS"), 2,
    )
    excel_raw = _s(values, "INGEST_EXCEL_MARKDOWN_MODE", "tabular").lower()
    if excel_raw not in ("tabular", "pandas_gfm", "markitdown"):
        warnings.warn(
            f"INGEST_EXCEL_MARKDOWN_MODE={excel_raw!r} invalid; defaulting to tabular",
            UserWarning,
            stacklevel=2,
        )
        mod.INGEST_EXCEL_MARKDOWN_MODE = "tabular"
    else:
        mod.INGEST_EXCEL_MARKDOWN_MODE = excel_raw
    mod.INGEST_EXCEL_FLATTEN_MERGES = parse_bool_env(
        values.get("INGEST_EXCEL_FLATTEN_MERGES"), default=True,
    )
    anchor_col = _s(values, "INGEST_ANCHOR_COLUMN")
    mod.INGEST_ANCHOR_COLUMN = anchor_col or None
    try:
        mod.INGEST_ANCHOR_COLUMN_INDEX = int(_s(values, "INGEST_ANCHOR_COLUMN_INDEX", "0"))
    except ValueError:
        warnings.warn(
            f"INGEST_ANCHOR_COLUMN_INDEX invalid; using 0",
            UserWarning,
            stacklevel=2,
        )
        mod.INGEST_ANCHOR_COLUMN_INDEX = 0
    mod.CROSS_ENCODER_LOGIT_BIAS = float(_s(values, "CROSS_ENCODER_LOGIT_BIAS", "0.25"))
    mod.RERANK_INSTRUCTION = _s(
        values,
        "RERANK_INSTRUCTION",
        "Retrieve the most relevant passage for the given question.",
    )
    mod.RFP_DB_ENCRYPTION_KEY = _s(values, "RFP_DB_ENCRYPTION_KEY")
    mod.MCP_REQUIRE_LOCAL_INFERENCE = parse_bool_env(
        values.get("MCP_REQUIRE_LOCAL_INFERENCE"), default=True,
    )
    mod.RETRIEVAL_AUDIT_ENABLED = parse_bool_env(values.get("RETRIEVAL_AUDIT_ENABLED"))
    mod.INGEST_QUARANTINE_SUSPICIOUS = parse_bool_env(
        values.get("INGEST_QUARANTINE_SUSPICIOUS"),
    )
    mod.MCP_LOG_REDACT = parse_bool_env(values.get("MCP_LOG_REDACT"), default=True)
    mod.LLM_PROVIDER = _s(values, "LLM_PROVIDER")
    mod.LLM_API_KEY = _s(values, "LLM_API_KEY")
    mod.LLM_MODEL = _s(values, "LLM_MODEL")
    mod.LLM_BASE_URL = _s(values, "LLM_BASE_URL")
    mod.LLM_MAX_OUTPUT_TOKENS = parse_positive_int_env(
        "LLM_MAX_OUTPUT_TOKENS", values.get("LLM_MAX_OUTPUT_TOKENS"), 8192,
    )
    chunk_size = parse_positive_int_env(
        "INGEST_CHUNK_SIZE_TOKENS", values.get("INGEST_CHUNK_SIZE_TOKENS"), 512,
    )
    if chunk_size > _MAX_INGEST_CHUNK_TOKENS:
        warnings.warn(
            f"INGEST_CHUNK_SIZE_TOKENS={chunk_size} exceeds {_MAX_INGEST_CHUNK_TOKENS}; clamping.",
            UserWarning,
            stacklevel=2,
        )
        chunk_size = _MAX_INGEST_CHUNK_TOKENS
    if chunk_size < _MIN_INGEST_CHUNK_TOKENS:
        chunk_size = _MIN_INGEST_CHUNK_TOKENS
    mod.INGEST_CHUNK_SIZE_TOKENS = chunk_size
    overlap = parse_positive_int_env(
        "INGEST_CHUNK_OVERLAP_TOKENS", values.get("INGEST_CHUNK_OVERLAP_TOKENS"), 64,
    )
    if overlap >= chunk_size:
        overlap = max(0, chunk_size - 1)
    mod.INGEST_CHUNK_OVERLAP_TOKENS = overlap
    mod.INGEST_MIN_CHUNK_CHARS = parse_positive_int_env(
        "INGEST_MIN_CHUNK_CHARS", values.get("INGEST_MIN_CHUNK_CHARS"), 40,
    )
    mod.INGEST_PARENT_CHILD_ROLLUP = parse_bool_env(
        values.get("INGEST_PARENT_CHILD_ROLLUP"), default=True,
    )
    parent_cap = parse_positive_int_env(
        "INGEST_PARENT_TEXT_MAX_CHARS",
        values.get("INGEST_PARENT_TEXT_MAX_CHARS"),
        8000,
    )
    mod.INGEST_PARENT_TEXT_MAX_CHARS = min(32_000, max(512, parent_cap))
    pdf_mode = _s(values, "INGEST_PDF_TABLE_MODE", "auto").lower()
    if pdf_mode not in ("auto", "markitdown_only"):
        warnings.warn(
            f"INGEST_PDF_TABLE_MODE={pdf_mode!r} invalid; defaulting to auto",
            UserWarning,
            stacklevel=2,
        )
        pdf_mode = "auto"
    mod.INGEST_PDF_TABLE_MODE = pdf_mode
    mod.INGEST_ENRICH_METADATA = parse_bool_env(
        values.get("INGEST_ENRICH_METADATA"), default=False,
    )
