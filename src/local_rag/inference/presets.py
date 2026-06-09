"""Production retrieval presets (model-server HTTP only)."""

from __future__ import annotations

from functools import lru_cache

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
    "RETRIEVAL_AUDIT_MODE": "auto",
    "INGEST_QUEUE_MODE": "auto",
}

# Settings preset id → search_stacks.json stack id
_PRESET_STACK_IDS: dict[str, str] = {
    "recommended": "multilingual",
    "higher_accuracy": "jina",
}

PRESET_STACK_IDS: dict[str, str] = dict(_PRESET_STACK_IDS)


@lru_cache(maxsize=1)
def _stack_rows_by_id() -> dict[str, dict]:
    from local_rag.models.product_data import search_stacks_by_id

    return search_stacks_by_id()


def _preset_env_from_stack(stack_id: str, *, retrieval_preset: str) -> dict[str, str]:
    row = _stack_rows_by_id().get(stack_id)
    if not row:
        raise ValueError(f"Unknown search stack: {stack_id}")
    embed_model = str(row.get("embedding_model", "") or "")
    from local_rag.index.embedding_functions import resolve_embedding_query_family

    return {
        **_SHARED_TUNING,
        "RETRIEVAL_PRESET": retrieval_preset,
        "EMBEDDING_MODEL": embed_model,
        "RERANKER_MODEL": str(row.get("reranker_model", "") or ""),
        "EMBEDDING_QUERY_FAMILY": resolve_embedding_query_family(embed_model),
        "INGEST_CHUNK_SIZE_TOKENS": str(row.get("chunk_tokens", 1024)),
        "INGEST_CHUNK_OVERLAP_TOKENS": str(row.get("overlap_tokens", 128)),
    }


@lru_cache(maxsize=1)
def _presets() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for preset_id, stack_id in _PRESET_STACK_IDS.items():
        out[preset_id] = _preset_env_from_stack(stack_id, retrieval_preset=preset_id)
    return out


def apply_preset_to_updates(preset_id: str) -> dict[str, str]:
    key = (preset_id or "recommended").strip().lower()
    built = _presets()
    return dict(built.get(key, built["recommended"]))


def recommended_preset() -> dict[str, str]:
    return dict(_presets()["recommended"])


def higher_accuracy_preset() -> dict[str, str]:
    return dict(_presets()["higher_accuracy"])


RECOMMENDED_PRESET: dict[str, str] = recommended_preset()
HIGHER_ACCURACY_PRESET: dict[str, str] = higher_accuracy_preset()


def list_inference_presets_for_api() -> list[dict[str, object]]:
    """Settings UI: preset id → stack models from search_stacks.json."""
    from local_rag.index.embedding_functions import resolve_embedding_query_family

    out: list[dict[str, object]] = []
    for preset_id, stack_id in _PRESET_STACK_IDS.items():
        row = _stack_rows_by_id().get(stack_id, {})
        embed = str(row.get("embedding_model", "") or "")
        rerank = str(row.get("reranker_model", "") or "")
        out.append({
            "preset_id": preset_id,
            "stack_id": stack_id,
            "label": str(row.get("label", preset_id)),
            "description": str(row.get("description", "")),
            "embedding_model": embed,
            "reranker_model": rerank,
            "embedding_query_family": resolve_embedding_query_family(embed),
            "chunk_tokens": int(row.get("chunk_tokens", 1024)),
            "overlap_tokens": int(row.get("overlap_tokens", 128)),
            "subtitle": f"{embed.split('/')[-1]} · {rerank.split('/')[-1]} · {row.get('chunk_tokens', 1024)} chunks",
        })
    return out
