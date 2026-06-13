"""Deterministic on-disk paths for offline catalog models."""

from __future__ import annotations

import os
import re

from local_rag.db.model_catalog_types import ModelClass

_MODELS_ROOT_ENV = "MODELS_ROOT"
_DEFAULT_MODELS_ROOT = "/models"

_CLASS_DIR: dict[ModelClass, str] = {
    ModelClass.OFFLINE_EMBEDDING: "embedding",
    ModelClass.OFFLINE_RERANKING: "reranking",
    ModelClass.OFFLINE_LLM: "llm",
}


def models_root() -> str:
    raw = (os.getenv(_MODELS_ROOT_ENV) or _DEFAULT_MODELS_ROOT).strip()
    return raw.rstrip("/") or _DEFAULT_MODELS_ROOT


def sanitize_repo_dir(repo_id: str) -> str:
    cleaned = repo_id.strip().replace("/", "__")
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", cleaned).strip("-") or "model"


def compute_local_dir(model_class: ModelClass, repo_id: str) -> str | None:
    """Return absolute download path for offline weight-bearing classes."""
    if model_class not in _CLASS_DIR:
        return None
    subdir = _CLASS_DIR[model_class]
    return f"{models_root()}/{subdir}/{sanitize_repo_dir(repo_id)}"


def model_class_for_catalog_role(role: str) -> ModelClass:
    normalized = (role or "").strip().lower()
    if normalized == "rerank":
        return ModelClass.OFFLINE_RERANKING
    if normalized == "chat":
        return ModelClass.ONLINE_LLM
    return ModelClass.OFFLINE_EMBEDDING
