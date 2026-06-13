"""Apply merged string values to ``local_rag.config`` module attributes."""

from __future__ import annotations

from types import ModuleType

from local_rag.logger import log
from local_rag.runtime_config.parse import (
    parse_bool_env,
    parse_positive_float_env,
    parse_positive_int_env,
)

_MAX_INGEST_CHUNK_TOKENS = 32768
_MIN_INGEST_CHUNK_TOKENS = 16


def _s(values: dict[str, str], key: str, default: str = "") -> str:
    return str(values.get(key, default)).strip()


def _put(mod: ModuleType, name: str, value: object) -> None:
    """Assign on ``local_rag.config`` without invoking ``config.__setattr__``."""
    vars(mod)[name] = value


def sync_config_module(mod: ModuleType, values: dict[str, str]) -> None:
    """Set typed attributes on local_rag.config from merged string map."""
    root = mod.PROJECT_ROOT
    _put(mod, "HF_OFFLINE", parse_bool_env(values.get("HF_OFFLINE"), default=False))
    _put(mod, "LOG_DIR", root / _s(values, "LOG_DIR", "logs"))
    _put(mod, "VECTOR_DB_PATH", root / _s(values, "VECTOR_DB_PATH", "vector_db"))
    _put(mod, "KNOWLEDGE_BASE_PATH", root / _s(values, "KNOWLEDGE_BASE_PATH", "knowledge_base"))
    _put(mod, "COLLECTION_NAME", _s(values, "COLLECTION_NAME", "smartd_kb"))
    _put(mod, "EMBEDDING_MODEL", _s(values, "EMBEDDING_MODEL"))
    _put(mod, "RERANKER_MODEL", _s(values, "RERANKER_MODEL"))
    _put(mod, "RETRIEVAL_PRESET", _s(values, "RETRIEVAL_PRESET", "recommended").lower())
    family_raw = _s(values, "EMBEDDING_QUERY_FAMILY") or _s(values, "LOCAL_EMBEDDING_FAMILY", "bge")
    _put(mod, "EMBEDDING_QUERY_FAMILY", family_raw.lower())
    _put(
        mod,
        "VECTOR_FETCH_PER_QUERY",
        parse_positive_int_env(
            "VECTOR_FETCH_PER_QUERY", values.get("VECTOR_FETCH_PER_QUERY"), 10,
        ),
    )
    _put(
        mod,
        "RERANK_POOL_MULTIPLIER",
        parse_positive_int_env(
            "RERANK_POOL_MULTIPLIER", values.get("RERANK_POOL_MULTIPLIER"), 4,
        ),
    )
    _put(mod, "RRF_K", parse_positive_int_env("RRF_K", values.get("RRF_K"), 60))
    _put(
        mod,
        "RRF_WEIGHT_DENSE",
        parse_positive_float_env(
            "RRF_WEIGHT_DENSE", values.get("RRF_WEIGHT_DENSE"), 1.0,
        ),
    )
    _put(
        mod,
        "RRF_WEIGHT_SPARSE",
        parse_positive_float_env(
            "RRF_WEIGHT_SPARSE", values.get("RRF_WEIGHT_SPARSE"), 1.0,
        ),
    )
    _put(mod, "QUERY_VARIANT_MODE", _s(values, "QUERY_VARIANT_MODE", "smart").lower())
    _put(
        mod,
        "QUERY_LONG_WORD_THRESHOLD",
        parse_positive_int_env(
            "QUERY_LONG_WORD_THRESHOLD", values.get("QUERY_LONG_WORD_THRESHOLD"), 12,
        ),
    )
    _put(
        mod,
        "QUERY_VARIANT_MAX",
        min(
            12,
            max(2, parse_positive_int_env("QUERY_VARIANT_MAX", values.get("QUERY_VARIANT_MAX"), 6)),
        ),
    )
    _put(mod, "RETRIEVAL_ENABLE_RESCUE", parse_bool_env(values.get("RETRIEVAL_ENABLE_RESCUE")))
    _put(mod, "RESCUE_MODE", _s(values, "RESCUE_MODE", "auto").lower())
    _put(
        mod,
        "RETRIEVAL_CONFIDENCE_THRESHOLD",
        parse_positive_float_env(
            "RETRIEVAL_CONFIDENCE_THRESHOLD",
            values.get("RETRIEVAL_CONFIDENCE_THRESHOLD"),
            0.45,
        ),
    )
    _put(
        mod,
        "RETRIEVAL_CONFIDENCE_MARGIN",
        parse_positive_float_env(
            "RETRIEVAL_CONFIDENCE_MARGIN",
            values.get("RETRIEVAL_CONFIDENCE_MARGIN"),
            0.05,
        ),
    )
    _put(
        mod,
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER",
        parse_positive_int_env(
            "RETRIEVAL_RESCUE_TOPN_MULTIPLIER",
            values.get("RETRIEVAL_RESCUE_TOPN_MULTIPLIER"),
            2,
        ),
    )
    _put(
        mod,
        "RETRIEVAL_RESCUE_VARIANT_MODE",
        _s(values, "RETRIEVAL_RESCUE_VARIANT_MODE", "smart").lower(),
    )
    _put(
        mod,
        "RETRIEVAL_LOG_NO_MATCH_CANDIDATES",
        parse_bool_env(values.get("RETRIEVAL_LOG_NO_MATCH_CANDIDATES")),
    )
    _put(mod, "NO_MATCH_FORENSICS_MODE", _s(values, "NO_MATCH_FORENSICS_MODE", "auto").lower())
    _put(
        mod,
        "RETRIEVAL_LOG_NO_MATCH_TOP_K",
        min(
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
    )
    _put(
        mod,
        "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS",
        min(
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
    )
    _put(
        mod,
        "RERANKER_MAX_CONCURRENT",
        parse_positive_int_env(
            "RERANKER_MAX_CONCURRENT", values.get("RERANKER_MAX_CONCURRENT"), 1,
        ),
    )
    _put(
        mod,
        "INGEST_BATCH_SIZE",
        parse_positive_int_env("INGEST_BATCH_SIZE", values.get("INGEST_BATCH_SIZE"), 32),
    )
    _put(
        mod,
        "INGEST_PARSE_WORKERS",
        parse_positive_int_env("INGEST_PARSE_WORKERS", values.get("INGEST_PARSE_WORKERS"), 2),
    )
    excel_raw = _s(values, "INGEST_EXCEL_MARKDOWN_MODE", "tabular").lower()
    if excel_raw not in ("tabular", "pandas_gfm", "markitdown"):
        log.warning(
            "INGEST_EXCEL_MARKDOWN_MODE=%r invalid; defaulting to tabular",
            excel_raw,
        )
        _put(mod, "INGEST_EXCEL_MARKDOWN_MODE", "tabular")
    else:
        _put(mod, "INGEST_EXCEL_MARKDOWN_MODE", excel_raw)
    _put(
        mod,
        "INGEST_EXCEL_FLATTEN_MERGES",
        parse_bool_env(values.get("INGEST_EXCEL_FLATTEN_MERGES"), default=True),
    )
    anchor_col = _s(values, "INGEST_ANCHOR_COLUMN")
    _put(mod, "INGEST_ANCHOR_COLUMN", anchor_col or None)
    try:
        _put(mod, "INGEST_ANCHOR_COLUMN_INDEX", int(_s(values, "INGEST_ANCHOR_COLUMN_INDEX", "0")))
    except ValueError:
        log.warning("INGEST_ANCHOR_COLUMN_INDEX invalid; using 0")
        _put(mod, "INGEST_ANCHOR_COLUMN_INDEX", 0)
    _put(
        mod,
        "RERANK_INSTRUCTION",
        _s(
            values,
            "RERANK_INSTRUCTION",
            "Retrieve the most relevant passage for the given question.",
        ),
    )
    _put(mod, "SMARTD_DB_ENCRYPTION_KEY", _s(values, "SMARTD_DB_ENCRYPTION_KEY"))
    _put(
        mod,
        "MCP_REQUIRE_LOCAL_INFERENCE",
        parse_bool_env(values.get("MCP_REQUIRE_LOCAL_INFERENCE"), default=True),
    )
    _put(mod, "RETRIEVAL_AUDIT_ENABLED", parse_bool_env(values.get("RETRIEVAL_AUDIT_ENABLED")))
    _put(mod, "RETRIEVAL_AUDIT_MODE", _s(values, "RETRIEVAL_AUDIT_MODE", "on").lower())
    _put(mod, "INGEST_QUEUE_ENABLED", parse_bool_env(values.get("INGEST_QUEUE_ENABLED")))
    _put(mod, "INGEST_QUEUE_MODE", _s(values, "INGEST_QUEUE_MODE", "auto").lower())
    _put(
        mod,
        "INGEST_QUARANTINE_SUSPICIOUS",
        parse_bool_env(values.get("INGEST_QUARANTINE_SUSPICIOUS")),
    )
    _put(mod, "MCP_LOG_REDACT", parse_bool_env(values.get("MCP_LOG_REDACT"), default=True))
    _put(mod, "EMBEDDING_INFERENCE_PROVIDER", _s(values, "EMBEDDING_INFERENCE_PROVIDER", "model_server"))
    _put(mod, "RERANKER_INFERENCE_PROVIDER", _s(values, "RERANKER_INFERENCE_PROVIDER", "model_server"))
    _put(mod, "JINA_API_KEY", _s(values, "JINA_API_KEY"))
    _put(mod, "COHERE_API_KEY", _s(values, "COHERE_API_KEY"))
    _put(mod, "LLM_PROVIDER", _s(values, "LLM_PROVIDER"))
    _put(mod, "LLM_API_KEY", _s(values, "LLM_API_KEY"))
    _put(mod, "LLM_MODEL", _s(values, "LLM_MODEL"))
    _put(mod, "LLM_BASE_URL", _s(values, "LLM_BASE_URL"))
    _put(
        mod,
        "LLM_MAX_OUTPUT_TOKENS",
        parse_positive_int_env(
            "LLM_MAX_OUTPUT_TOKENS", values.get("LLM_MAX_OUTPUT_TOKENS"), 8192,
        ),
    )
    chunk_size = parse_positive_int_env(
        "INGEST_CHUNK_SIZE_TOKENS", values.get("INGEST_CHUNK_SIZE_TOKENS"), 512,
    )
    if chunk_size > _MAX_INGEST_CHUNK_TOKENS:
        log.warning(
            "INGEST_CHUNK_SIZE_TOKENS=%d exceeds %d; clamping.",
            chunk_size,
            _MAX_INGEST_CHUNK_TOKENS,
        )
        chunk_size = _MAX_INGEST_CHUNK_TOKENS
    if chunk_size < _MIN_INGEST_CHUNK_TOKENS:
        chunk_size = _MIN_INGEST_CHUNK_TOKENS
    _put(mod, "INGEST_CHUNK_SIZE_TOKENS", chunk_size)
    overlap = parse_positive_int_env(
        "INGEST_CHUNK_OVERLAP_TOKENS", values.get("INGEST_CHUNK_OVERLAP_TOKENS"), 64,
    )
    if overlap >= chunk_size:
        overlap = max(0, chunk_size - 1)
    _put(mod, "INGEST_CHUNK_OVERLAP_TOKENS", overlap)
    _put(
        mod,
        "INGEST_MIN_CHUNK_CHARS",
        parse_positive_int_env(
            "INGEST_MIN_CHUNK_CHARS", values.get("INGEST_MIN_CHUNK_CHARS"), 40,
        ),
    )
    _put(
        mod,
        "INGEST_TABULAR_MIN_CHUNK_CHARS",
        parse_positive_int_env(
            "INGEST_TABULAR_MIN_CHUNK_CHARS",
            values.get("INGEST_TABULAR_MIN_CHUNK_CHARS"),
            20,
        ),
    )
    _put(
        mod,
        "INGEST_PARENT_CHILD_ROLLUP",
        parse_bool_env(values.get("INGEST_PARENT_CHILD_ROLLUP"), default=True),
    )
    parent_cap = parse_positive_int_env(
        "INGEST_PARENT_TEXT_MAX_CHARS",
        values.get("INGEST_PARENT_TEXT_MAX_CHARS"),
        8000,
    )
    _put(mod, "INGEST_PARENT_TEXT_MAX_CHARS", min(32_000, max(512, parent_cap)))
    pdf_mode = _s(values, "INGEST_PDF_TABLE_MODE", "auto").lower()
    if pdf_mode not in ("auto", "markitdown_only"):
        log.warning("INGEST_PDF_TABLE_MODE=%r invalid; defaulting to auto", pdf_mode)
        pdf_mode = "auto"
    _put(mod, "INGEST_PDF_TABLE_MODE", pdf_mode)
    _put(
        mod,
        "INGEST_ENRICH_METADATA",
        parse_bool_env(values.get("INGEST_ENRICH_METADATA"), default=False),
    )
