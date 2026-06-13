"""Block-to-manifest slice helpers for design compiler."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility.catalog import get_model_spec
from local_rag.compatibility.inference_provider import resolve_inference_provider
from local_rag.index.embedding_functions import resolve_embedding_query_family

ORG_ID_PLACEHOLDER = "{org_id}"
PROJECT_ID_PLACEHOLDER = "{project_id}"

_VARIANT_MODES = frozenset({"minimal", "smart", "full", "hyde"})
_RETRIEVAL_MODES = frozenset({"hybrid", "vector", "bm25"})


def resolve_retrieval_mode(retrieve_block: dict[str, Any] | None) -> str:
    if not retrieve_block:
        return "hybrid"
    raw_mode = str(retrieve_block.get("mode", "")).strip().lower()
    if raw_mode in _RETRIEVAL_MODES:
        return raw_mode
    if retrieve_block.get("hybrid") is False:
        return "vector"
    return "hybrid"


def chunk_settings(chunk_block: dict[str, Any] | None) -> tuple[int, int, dict[str, Any]]:
    chunk_tokens = 512
    overlap_tokens = 64
    tabular: dict[str, Any] = {"mode": "tabular", "anchor_column": None, "anchor_column_index": 0}
    if not chunk_block:
        return chunk_tokens, overlap_tokens, tabular
    chunk_tokens = int(chunk_block.get("chunk_tokens", 512))
    overlap_tokens = int(chunk_block.get("overlap_tokens", 64))
    raw_anchor = chunk_block.get("anchor_column")
    if raw_anchor is not None:
        anchor_name = str(raw_anchor).strip()
        tabular["anchor_column"] = anchor_name or None
    if chunk_block.get("anchor_column_index") is not None:
        tabular["anchor_column_index"] = int(chunk_block["anchor_column_index"])
    overrides = chunk_block.get("sheet_overrides")
    if isinstance(overrides, dict) and overrides:
        tabular["sheet_overrides"] = overrides
    file_overrides = chunk_block.get("file_overrides")
    if isinstance(file_overrides, dict) and file_overrides:
        tabular["file_overrides"] = file_overrides
    return chunk_tokens, overlap_tokens, tabular


def retrieval_settings(
    retrieve_block: dict[str, Any] | None,
    *,
    rerank_id: str,
    rerank_provider: str = "model_server",
) -> dict[str, Any]:
    variant_mode = "smart"
    retrieval_mode = resolve_retrieval_mode(retrieve_block)
    confidence_threshold = None
    top_k = None
    if retrieve_block:
        raw_mode = str(retrieve_block.get("variant_mode", "smart")).strip().lower()
        if raw_mode in _VARIANT_MODES:
            variant_mode = raw_mode
        if retrieve_block.get("confidence_threshold") is not None:
            confidence_threshold = float(retrieve_block["confidence_threshold"])
        if retrieve_block.get("top_k") is not None:
            top_k = int(retrieve_block["top_k"])
    retrieval: dict[str, Any] = {
        "mode": retrieval_mode,
        "profile": "balanced",
        "variant_mode": variant_mode,
        "rerank": {
            "provider": rerank_provider,
            "model": rerank_id,
        },
    }
    if confidence_threshold is not None:
        retrieval["confidence_threshold"] = confidence_threshold
    if top_k is not None:
        retrieval["top_k"] = top_k
    return retrieval


def model_block_to_slice(
    embed_block: dict[str, Any],
    rerank_block: dict[str, Any],
    chunk_block: dict[str, Any] | None,
    retrieve_block: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from local_rag.db.model_catalog_defaults import default_embedding_repo_id, default_reranker_repo_id

    default_embed = default_embedding_repo_id() or ""
    default_rerank = default_reranker_repo_id() or ""
    embed_id = str(embed_block.get("model_id") or default_embed)
    rerank_id = str(rerank_block.get("model_id") or default_rerank)
    embed_spec = get_model_spec(embed_id)
    embed_provider = resolve_inference_provider(embed_id)
    rerank_provider = resolve_inference_provider(rerank_id)
    chunk_tokens, overlap_tokens, tabular = chunk_settings(chunk_block)
    retrieval = retrieval_settings(
        retrieve_block,
        rerank_id=rerank_id,
        rerank_provider=rerank_provider,
    )
    return {
        "embedding": {
            "provider": embed_provider,
            "model": embed_id,
            "family": resolve_embedding_query_family(embed_id),
            "tier": embed_spec.tier if embed_spec else "unknown",
        },
        "retrieval": retrieval,
        "chunking": {
            "prose": {
                "chunk_tokens": chunk_tokens,
                "overlap_tokens": overlap_tokens,
                "min_chars": 40,
            },
            "tabular": tabular,
        },
    }
