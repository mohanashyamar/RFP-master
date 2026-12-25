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
    raw_id = (model_id or "").strip()
    if not raw_id or ".." in raw_id or raw_id in {".", "/"}:
        raise ValueError(f"Invalid model_id: {model_id!r}")
    normalized = model_class.strip().lower()
    subdir = _CLASS_SUBDIRS.get(normalized)
    if not subdir:
        raise ValueError(f"Unsupported model_class: {model_class}")
    base_dir = (models_root_path() / subdir).resolve()
    target = (base_dir / sanitize_repo_dir(raw_id)).resolve()
    try:
        target.relative_to(base_dir)
    except ValueError as exc:
        raise ValueError("Resolved catalog path escapes allowed model storage.") from exc
    if target == base_dir:
        raise ValueError("Resolved catalog path cannot be the storage root.")
    return target


def _is_within_root(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _configured_catalog_roots() -> list[Path]:
    """Return lexical catalog roots from process config, without touching the filesystem."""
    models_root = (os.getenv("MODELS_ROOT") or "/models").strip().rstrip("/") or "/models"
    roots = [Path(os.path.normpath(models_root))]
    local_raw = (os.getenv("LOCAL_MODELS_DIR") or "").strip()
    if local_raw:
        roots.append(Path(os.path.normpath(local_raw)))
    return roots


def resolve_catalog_dir(local_dir: str) -> Path:
    """Rebuild local_dir under a trusted catalog root without probing request paths."""
    raw = local_dir.strip()
    if not raw:
        raise ValueError("local_dir is required.")
    lexical = Path(os.path.normpath(raw))
    if not lexical.is_absolute():
        raise ValueError("local_dir must be an absolute path.")
    for root in _configured_catalog_roots():
        if lexical == root or not _is_within_root(lexical, root):
            continue
        rebuilt = root
        for part in lexical.relative_to(root).parts:
            if part in {"", ".", ".."}:
                raise ValueError("local_dir is outside allowed model storage.")
            rebuilt = rebuilt / sanitize_repo_dir(part)
        return rebuilt
    raise ValueError("local_dir is outside allowed model storage.")
