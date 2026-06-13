"""Retrieval tuning presets (no model/stack binding)."""

from __future__ import annotations

_SHARED_TUNING: dict[str, str] = {
    "RERANK_POOL_MULTIPLIER": "4",
    "QUERY_VARIANT_MODE": "smart",
    "RETRIEVAL_CONFIDENCE_THRESHOLD": "0.45",
    "QUERY_ROUTING_MODE": "auto",
    "MULTI_HOP_MODE": "auto",
    "QUERY_CACHE_MODE": "auto",
    "GROUNDING_CHECK_MODE": "auto",
    "INGEST_CHUNKER_MODE": "auto",
    "RESCUE_MODE": "auto",
    "NO_MATCH_FORENSICS_MODE": "auto",
    "RETRIEVAL_AUDIT_MODE": "on",
    "INGEST_QUEUE_MODE": "auto",
}

_PRESETS: dict[str, dict[str, str]] = {
    "recommended": {**_SHARED_TUNING, "RETRIEVAL_PRESET": "recommended"},
    "higher_accuracy": {**_SHARED_TUNING, "RETRIEVAL_PRESET": "higher_accuracy"},
}


def apply_preset_to_updates(preset_id: str) -> dict[str, str]:
    key = (preset_id or "recommended").strip().lower()
    return dict(_PRESETS.get(key, _PRESETS["recommended"]))
