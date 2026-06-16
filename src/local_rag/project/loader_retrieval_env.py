"""Manifest retrieval block → runtime env key mapping."""

from __future__ import annotations

from typing import Any, Callable

_ADAPTIVE_RETRIEVAL_FIELDS: tuple[tuple[str, str], ...] = (
    ("query_routing", "QUERY_ROUTING_MODE"),
    ("multi_hop", "MULTI_HOP_MODE"),
    ("query_cache", "QUERY_CACHE_MODE"),
    ("rescue", "RESCUE_MODE"),
    ("no_match_forensics", "NO_MATCH_FORENSICS_MODE"),
)

_RETRIEVAL_INT_FIELDS: tuple[tuple[str, str], ...] = (
    ("top_k", "RETRIEVAL_LOG_NO_MATCH_TOP_K"),
    ("multi_hop_max_subqueries", "MULTI_HOP_MAX_SUBQUERIES"),
    ("vector_fetch_per_query", "VECTOR_FETCH_PER_QUERY"),
    ("rerank_pool_multiplier", "RERANK_POOL_MULTIPLIER"),
    ("rrf_k", "RRF_K"),
    ("rescue_topn_multiplier", "RETRIEVAL_RESCUE_TOPN_MULTIPLIER"),
)

_RETRIEVAL_FLOAT_FIELDS: tuple[tuple[str, str], ...] = (
    ("confidence_threshold", "RETRIEVAL_CONFIDENCE_THRESHOLD"),
    ("rrf_weight_dense", "RRF_WEIGHT_DENSE"),
    ("rrf_weight_sparse", "RRF_WEIGHT_SPARSE"),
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


def _typed_env_updates(
    retrieval: dict[str, Any],
    fields: tuple[tuple[str, str], ...],
    cast: Callable[[Any], int | float],
) -> dict[str, str]:
    updates: dict[str, str] = {}
    for field, env_key in fields:
        if retrieval.get(field) is not None:
            updates[env_key] = str(cast(retrieval[field]))
    return updates


def _profile_env_updates(retrieval: dict[str, Any]) -> dict[str, str]:
    profile = str(retrieval.get("profile", "") or "").strip()
    if not profile:
        return {}
    from local_rag.core.config_registry.model_fields import retrieval_preset_for_profile
    from local_rag.retrieval.profile_tuning import retrieval_profile_env_updates

    updates: dict[str, str] = {}
    preset = retrieval_preset_for_profile(profile)
    if preset:
        updates["RETRIEVAL_PRESET"] = preset
    updates.update(retrieval_profile_env_updates(profile))
    return updates


def _provider_env_updates(retrieval: dict[str, Any]) -> dict[str, str]:
    providers = retrieval.get("providers")
    if not isinstance(providers, list) or not providers:
        return {}
    names = [str(provider).strip() for provider in providers if str(provider).strip()]
    if not names:
        return {}
    return {"RETRIEVAL_PROVIDERS": ",".join(names)}


def retrieval_env_updates(retrieval: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    updates.update(_profile_env_updates(retrieval))
    updates.update(_typed_env_updates(retrieval, _RETRIEVAL_FLOAT_FIELDS, float))
    updates.update(_typed_env_updates(retrieval, _RETRIEVAL_INT_FIELDS, int))
    updates.update(_provider_env_updates(retrieval))
    updates.update(adaptive_env_updates(retrieval.get("adaptive"), _ADAPTIVE_RETRIEVAL_FIELDS))
    if retrieval.get("rerank_instruction"):
        updates["RERANK_INSTRUCTION"] = str(retrieval["rerank_instruction"]).strip()
    return updates
