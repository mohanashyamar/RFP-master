"""Validate catalog model directories stay under configured storage roots."""

from __future__ import annotations

import os
import re
from pathlib import Path

_CLASS_SUBDIRS: dict[str, str] = {
    "offline_embedding": "embedding",
    "embedding": "embedding",
    "offline_reranking": "reranking",
    "reranking": "reranking",
    "rerank": "reranking",
    "offline_llm": "llm",
    "llm": "llm",
}


def models_root_path() -> Path:
    root = (os.getenv("MODELS_ROOT") or "/models").strip().rstrip("/") or "/models"
    return Path(root).resolve()


def local_models_dir_path() -> Path | None:
    raw = (os.getenv("LOCAL_MODELS_DIR") or "").strip()
    if not raw:
        return None
    return Path(raw).resolve()


def allowed_catalog_roots() -> list[Path]:
    roots = [models_root_path()]
    local_root = local_models_dir_path()
    if local_root is not None:
        roots.append(local_root)
    return roots


def sanitize_repo_dir(repo_id: str) -> str:
    cleaned = repo_id.strip().replace("/", "__").replace("\\", "__")
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", cleaned).strip("-") or "model"


def catalog_storage_path(model_id: str, model_class: str) -> Path:
    """Build the canonical on-disk path for a catalog model (no user-supplied paths)."""
    normalized = model_class.strip().lower()
    subdir = _CLASS_SUBDIRS.get(normalized)
    if not subdir:
        raise ValueError(f"Unsupported model_class: {model_class}")
    return models_root_path() / subdir / sanitize_repo_dir(model_id)


def resolve_catalog_dir(local_dir: str) -> Path:
    """Resolve local_dir and ensure it stays under MODELS_ROOT or LOCAL_MODELS_DIR."""
    raw = local_dir.strip()
    if not raw:
        raise ValueError("local_dir is required.")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise ValueError("local_dir must be an absolute path.")
    resolved = candidate.resolve()
    for root in allowed_catalog_roots():
        try:
            resolved.relative_to(root)
            return resolved
        except ValueError:
            continue
    raise ValueError("local_dir is outside allowed model storage.")
