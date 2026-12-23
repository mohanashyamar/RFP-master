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
_ADAPTIVE_MODES = frozenset({"off", "auto", "on"})
_CHUNKER_STRATEGIES = frozenset({"auto", "recursive", "semantic"})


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
    if overlap_tokens >= chunk_tokens:
        overlap_tokens = max(0, chunk_tokens - 1)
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


def _parse_retrieve_adaptive(retrieve_block: dict[str, Any]) -> dict[str, Any]:
    adaptive: dict[str, Any] = {}
    raw_multi_hop = str(retrieve_block.get("multi_hop_mode", "auto")).strip().lower()
    if raw_multi_hop in _ADAPTIVE_MODES:
        adaptive["multi_hop"] = raw_multi_hop
    raw_routing = str(retrieve_block.get("query_routing_mode", "auto")).strip().lower()
    if raw_routing in _ADAPTIVE_MODES:
        adaptive["query_routing"] = raw_routing
    return adaptive


def _parse_retrieval_tuning(retrieve_block: dict[str, Any]) -> dict[str, Any]:
    tuning: dict[str, Any] = {}
    tuning_fields = (
        ("vector_fetch_per_query", int),
        ("rerank_pool_multiplier", int),
        ("rrf_k", int),
        ("rrf_weight_dense", float),
        ("rrf_weight_sparse", float),
        ("rescue_topn_multiplier", int),
    )
    for field, caster in tuning_fields:
        if retrieve_block.get(field) is not None:
            tuning[field] = caster(retrieve_block[field])
    if retrieve_block.get("rerank_instruction"):
        tuning["rerank_instruction"] = str(retrieve_block["rerank_instruction"]).strip()
    return tuning


def _parse_retrieve_block_fields(retrieve_block: dict[str, Any]) -> dict[str, Any]:
    variant_mode = str(retrieve_block.get("variant_mode", "smart")).strip().lower()
    raw_providers = retrieve_block.get("retrieval_providers")
    provider_names: list[str] = []
    if isinstance(raw_providers, list):
        provider_names = [str(provider).strip() for provider in raw_providers if str(provider).strip()]
    return {
        "variant_mode": variant_mode if variant_mode in _VARIANT_MODES else "smart",
        "confidence_threshold": (
            float(retrieve_block["confidence_threshold"])
            if retrieve_block.get("confidence_threshold") is not None
            else None
        ),
        "top_k": int(retrieve_block["top_k"]) if retrieve_block.get("top_k") is not None else None,
        "adaptive": _parse_retrieve_adaptive(retrieve_block),
        "multi_hop_max_subqueries": (
            int(retrieve_block["multi_hop_max_subqueries"])
            if retrieve_block.get("multi_hop_max_subqueries") is not None
            else None
        ),
        "provider_names": provider_names,
        "retrieval_tuning": _parse_retrieval_tuning(retrieve_block),
    }


def retrieval_settings(
    retrieve_block: dict[str, Any] | None,
    *,
    rerank_id: str,
    rerank_provider: str = "model_server",
) -> dict[str, Any]:
    retrieval_mode = resolve_retrieval_mode(retrieve_block)
    parsed = _parse_retrieve_block_fields(retrieve_block) if retrieve_block else {}
    variant_mode = parsed.get("variant_mode", "smart")
    confidence_threshold = parsed.get("confidence_threshold")
    top_k = parsed.get("top_k")
    adaptive = parsed.get("adaptive", {})
    multi_hop_max_subqueries = parsed.get("multi_hop_max_subqueries")
    provider_names = parsed.get("provider_names", [])
    retrieval_tuning = parsed.get("retrieval_tuning", {})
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
    if adaptive:
        retrieval["adaptive"] = adaptive
    if multi_hop_max_subqueries is not None:
        retrieval["multi_hop_max_subqueries"] = multi_hop_max_subqueries
    if provider_names:
        retrieval["providers"] = provider_names
    if retrieval_tuning:
        retrieval.update(retrieval_tuning)
    return retrieval


def prose_chunk_settings(chunk_block: dict[str, Any] | None) -> dict[str, Any]:
    chunk_tokens, overlap_tokens, _ = chunk_settings(chunk_block)
    strategy = "auto"
    if chunk_block:
        raw_strategy = str(
            chunk_block.get("chunker_strategy") or chunk_block.get("strategy") or "auto",
        ).strip().lower()
        if raw_strategy in _CHUNKER_STRATEGIES:
            strategy = raw_strategy
    return {
        "chunk_tokens": chunk_tokens,
        "overlap_tokens": overlap_tokens,
        "min_chars": 40,
        "strategy": strategy,
    }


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
    _, _, tabular = chunk_settings(chunk_block)
    prose = prose_chunk_settings(chunk_block)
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
            "prose": prose,
            "tabular": tabular,
        },
    }
