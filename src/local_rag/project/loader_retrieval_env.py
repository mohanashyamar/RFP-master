"""Manifest retrieval block → runtime env key mapping."""

from __future__ import annotations

from typing import Any

_ADAPTIVE_RETRIEVAL_FIELDS: tuple[tuple[str, str], ...] = (
    ("query_routing", "QUERY_ROUTING_MODE"),
    ("multi_hop", "MULTI_HOP_MODE"),
    ("query_cache", "QUERY_CACHE_MODE"),
    ("rescue", "RESCUE_MODE"),
    ("no_match_forensics", "NO_MATCH_FORENSICS_MODE"),
)


def adaptive_env_updates(adaptive: Any, fields: tuple[tuple[str, str], ...]) -> dict[str, str]:
    if not isinstance(adaptive, dict):
        return {}
    updates: dict[str, str] = {}
    for manifest_key, env_key in fields:
        value = str(adaptive.get(manifest_key, "") or "").strip().lower()
        if value:
            updates[env_key] = value
    return updates


def retrieval_env_updates(retrieval: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    profile = str(retrieval.get("profile", "") or "").strip()
    if profile:
        from local_rag.core.config_registry.model_fields import retrieval_preset_for_profile
        from local_rag.retrieval.profile_tuning import retrieval_profile_env_updates

        preset = retrieval_preset_for_profile(profile)
        if preset:
            updates["RETRIEVAL_PRESET"] = preset
        updates.update(retrieval_profile_env_updates(profile))
    if retrieval.get("confidence_threshold") is not None:
        updates["RETRIEVAL_CONFIDENCE_THRESHOLD"] = str(float(retrieval["confidence_threshold"]))
    if retrieval.get("top_k") is not None:
        updates["RETRIEVAL_LOG_NO_MATCH_TOP_K"] = str(int(retrieval["top_k"]))
    if retrieval.get("multi_hop_max_subqueries") is not None:
        updates["MULTI_HOP_MAX_SUBQUERIES"] = str(int(retrieval["multi_hop_max_subqueries"]))
    providers = retrieval.get("providers")
    if isinstance(providers, list) and providers:
        names = [str(p).strip() for p in providers if str(p).strip()]
        if names:
            updates["RETRIEVAL_PROVIDERS"] = ",".join(names)
    updates.update(adaptive_env_updates(retrieval.get("adaptive"), _ADAPTIVE_RETRIEVAL_FIELDS))
    if retrieval.get("vector_fetch_per_query") is not None:
        updates["VECTOR_FETCH_PER_QUERY"] = str(int(retrieval["vector_fetch_per_query"]))
    if retrieval.get("rerank_pool_multiplier") is not None:
        updates["RERANK_POOL_MULTIPLIER"] = str(int(retrieval["rerank_pool_multiplier"]))
    if retrieval.get("rrf_k") is not None:
        updates["RRF_K"] = str(int(retrieval["rrf_k"]))
    if retrieval.get("rrf_weight_dense") is not None:
        updates["RRF_WEIGHT_DENSE"] = str(float(retrieval["rrf_weight_dense"]))
    if retrieval.get("rrf_weight_sparse") is not None:
        updates["RRF_WEIGHT_SPARSE"] = str(float(retrieval["rrf_weight_sparse"]))
    if retrieval.get("rerank_instruction"):
        updates["RERANK_INSTRUCTION"] = str(retrieval["rerank_instruction"]).strip()
    if retrieval.get("rescue_topn_multiplier") is not None:
        updates["RETRIEVAL_RESCUE_TOPN_MULTIPLIER"] = str(int(retrieval["rescue_topn_multiplier"]))
    return updates
