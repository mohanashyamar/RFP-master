"""Fingerprint ingest settings that affect chunking, parsing, or embeddings."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from local_rag.core.rag_config import RAGConfig


def _fingerprint_payload(cfg: RAGConfig) -> dict[str, Any]:
    ingest = cfg.ingest
    return {
        "embedding_model": cfg.models.embedding_model,
        "chunk_size_tokens": ingest.chunk_size_tokens,
        "chunk_overlap_tokens": ingest.chunk_overlap_tokens,
        "min_chunk_chars": ingest.min_chunk_chars,
        "tabular_min_chars": ingest.tabular_min_chars,
        "parent_child_rollup": ingest.parent_child_rollup,
        "parent_text_max_chars": ingest.parent_text_max_chars,
        "pdf_table_mode": ingest.pdf_table_mode,
        "excel_markdown_mode": ingest.excel_markdown_mode,
        "excel_flatten_merges": ingest.excel_flatten_merges,
        "anchor_column": ingest.anchor_column,
        "anchor_column_index": ingest.anchor_column_index,
        "tabular_matrix_threshold": ingest.tabular_matrix_threshold,
        "tabular_transposed_threshold": ingest.tabular_transposed_threshold,
        "tabular_pivot_threshold": ingest.tabular_pivot_threshold,
        "tabular_min_shape_confidence": ingest.tabular_min_shape_confidence,
        "tabular_group_summary_max_rows": ingest.tabular_group_summary_max_rows,
        "tabular_sheet_overrides": ingest.tabular_sheet_overrides,
        "tabular_file_overrides": ingest.tabular_file_overrides,
        "enrich_metadata": ingest.enrich_metadata,
        "corpus_tags": ingest.corpus_tags,
        "content_hash_excludes_source_prefix": ingest.content_hash_excludes_source_prefix,
        "chunker_mode": ingest.chunker_mode,
        "max_chunk_embed_tokens": ingest.max_chunk_embed_tokens,
    }


def ingest_config_fingerprint(cfg: RAGConfig | None = None) -> str:
    """Stable short hash for skip-cache invalidation when ingest semantics change."""
    if cfg is None:
        from local_rag.runtime_config.access import active_rag_config

        cfg = active_rag_config()
    text = json.dumps(_fingerprint_payload(cfg), sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
