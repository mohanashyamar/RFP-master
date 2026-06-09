"""Manifest retrieval.profile → runtime tuning env keys.

``retrieval.profile`` also maps to ``RETRIEVAL_PRESET`` via
``config_registry.model_fields.RETRIEVAL_PROFILE_TO_PRESET``. This module owns
speed/quality tuning keys (vector fetch, rerank pool, etc.).
"""

from __future__ import annotations

from typing import Mapping

_PROFILE_TUNING: dict[str, dict[str, str]] = {
    "fast": {
        "QUERY_VARIANT_MODE": "minimal",
        "VECTOR_FETCH_PER_QUERY": "6",
        "RERANK_POOL_MULTIPLIER": "3",
        "RETRIEVAL_ENABLE_RESCUE": "false",
    },
    "balanced": {
        "QUERY_VARIANT_MODE": "minimal",
        "VECTOR_FETCH_PER_QUERY": "8",
        "RERANK_POOL_MULTIPLIER": "5",
        "RETRIEVAL_ENABLE_RESCUE": "true",
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER": "2",
    },
    "quality": {
        "QUERY_VARIANT_MODE": "full",
        "VECTOR_FETCH_PER_QUERY": "10",
        "RERANK_POOL_MULTIPLIER": "6",
        "RETRIEVAL_ENABLE_RESCUE": "true",
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER": "2",
    },
    "strict": {
        "QUERY_VARIANT_MODE": "full",
        "VECTOR_FETCH_PER_QUERY": "10",
        "RERANK_POOL_MULTIPLIER": "6",
        "RETRIEVAL_ENABLE_RESCUE": "true",
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER": "2",
        "RETRIEVAL_CONFIDENCE_THRESHOLD": "0.55",
    },
}


def retrieval_profile_env_updates(profile: str) -> dict[str, str]:
    """Return tuning env updates for a manifest ``retrieval.profile`` value."""
    key = str(profile or "").strip().lower()
    if not key:
        return {}
    tuning = _PROFILE_TUNING.get(key)
    if tuning is None:
        return {}
    return dict(tuning)


def supported_retrieval_profiles() -> frozenset[str]:
    return frozenset(_PROFILE_TUNING.keys())


def profile_tuning_for_api() -> Mapping[str, Mapping[str, str]]:
    return _PROFILE_TUNING
