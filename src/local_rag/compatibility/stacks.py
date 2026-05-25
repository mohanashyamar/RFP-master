"""Enterprise Search Stacks — user-facing presets mapped to models."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from local_rag.compatibility.types import SearchStackSpec
from local_rag.runtime_config.paths import active_project_root


def _stacks_path() -> Path:
    return active_project_root() / "models" / "search_stacks.json"


@lru_cache(maxsize=1)
def load_search_stacks() -> dict[str, SearchStackSpec]:
    path = _stacks_path()
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    stacks = data.get("stacks") or []
    return {str(s["id"]): SearchStackSpec.from_dict(s) for s in stacks}


def clear_search_stacks_cache() -> None:
    """Invalidate cached search stacks after catalog or stack files change."""
    load_search_stacks.cache_clear()


def clear_compatibility_caches() -> None:
    """Clear all compatibility LRU caches (catalog + stacks)."""
    clear_search_stacks_cache()
    from local_rag.compatibility.catalog import clear_catalog_cache

    clear_catalog_cache()


def default_stack_id() -> str:
    path = _stacks_path()
    if not path.is_file():
        return "balanced"
    data = json.loads(path.read_text(encoding="utf-8"))
    return str(data.get("default_stack_id", "balanced"))


def get_search_stack(stack_id: str) -> SearchStackSpec | None:
    return load_search_stacks().get(stack_id)


def list_stacks_for_ui() -> list[dict[str, Any]]:
    """Public stack metadata for RAG Studio (no raw HF ids)."""
    return [
        {
            "id": spec.id,
            "label": spec.label,
            "description": spec.description,
            "min_recommended_ram_gb": spec.min_recommended_ram_gb,
        }
        for spec in load_search_stacks().values()
    ]


def apply_stack_to_manifest_slice(stack_id: str) -> dict[str, Any]:
    """Expand stack id into manifest embedding/retrieval/chunking fields."""
    stack = get_search_stack(stack_id)
    if stack is None:
        raise ValueError(f"Unknown search stack: {stack_id}")
    from local_rag.compatibility.catalog import get_model_spec
    from local_rag.index.embedding_functions import resolve_local_embedding_family

    embed = get_model_spec(stack.embedding_model)
    family = resolve_local_embedding_family(stack.embedding_model)
    return {
        "search_stack": stack_id,
        "embedding": {
            "provider": "local",
            "model": stack.embedding_model,
            "family": family,
            "tier": embed.tier if embed else "curated",
        },
        "retrieval": {
            "mode": "hybrid",
            "profile": stack.retrieval_profile,
            "variant_mode": "smart",
            "rerank": {
                "provider": "local",
                "model": stack.reranker_model,
            },
        },
        "chunking": {
            "prose": {
                "chunk_tokens": stack.chunk_tokens,
                "overlap_tokens": stack.overlap_tokens,
                "min_chars": 40,
            },
        },
    }
