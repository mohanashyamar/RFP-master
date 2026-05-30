"""Startup checks for managed local HuggingFace models."""

from __future__ import annotations

import os
from typing import Any

from local_rag.embeddings.registry import resolve_embedding_provider
from local_rag.inference.hf_offline import is_hf_offline
from local_rag.logger import log
from local_rag.models import download_model, is_installed
from local_rag.models.paths import local_models_registry_root, local_models_root
from local_rag.rerankers.registry import resolve_rerank_provider


def local_model_status(embedding_model: str, reranker_model: str) -> dict[str, bool]:
    """Report whether embedding and reranker refs are installed under ``models/local/``."""
    return {
        "embedding_installed": is_installed(embedding_model) if embedding_model else False,
        "reranker_installed": is_installed(reranker_model) if reranker_model else False,
    }


def _auto_download_enabled() -> bool:
    return os.getenv("SMARTD_AUTO_DOWNLOAD_MODELS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def ensure_local_models(
    manifest: dict[str, Any] | None,
    *,
    embedding_model: str,
    reranker_model: str,
) -> dict[str, bool]:
    """
    Verify or download local embedding/rerank models when manifest uses local providers.

    Raises RuntimeError with download instructions when a required model is missing.
    """
    from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url

    if resolve_embedding_server_url(embedding_model) or os.getenv("EMBEDDING_SERVER_URL", "").strip():
        return {
            "embedding_installed": True,
            "reranker_installed": bool(
                resolve_reranker_server_url(reranker_model)
                or os.getenv("RERANKER_SERVER_URL", "").strip()
            ),
        }
    try:
        local_models_root().mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    local_models_registry_root().mkdir(parents=True, exist_ok=True)
    man = manifest or {}
    emb_provider = resolve_embedding_provider(man)
    rerank_provider = resolve_rerank_provider(man)
    status = local_model_status(embedding_model, reranker_model)
    missing: list[str] = []
    if emb_provider == "local" and embedding_model and not status["embedding_installed"]:
        missing.append(embedding_model)
    if rerank_provider == "local" and reranker_model and not status["reranker_installed"]:
        missing.append(reranker_model)
    if not missing:
        if emb_provider == "local" and embedding_model:
            from local_rag.models.local_registry import assert_model_integrity

            assert_model_integrity(embedding_model)
        if rerank_provider == "local" and reranker_model:
            from local_rag.models.local_registry import assert_model_integrity

            assert_model_integrity(reranker_model)
        return status
    if _auto_download_enabled():
        for model_id in missing:
            log.info(f"[models] Auto-downloading {model_id}")
            download_model(model_id)
        return local_model_status(embedding_model, reranker_model)
    ids = ", ".join(missing)
    require_local = os.getenv("SMARTD_REQUIRE_LOCAL_MODELS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if is_hf_offline() or require_local:
        raise RuntimeError(
            f"Local model(s) not installed: {ids}. "
            f"Download via POST /api/models/download or set SMARTD_AUTO_DOWNLOAD_MODELS=1. "
            f"See models/local/README.md."
        )
    log.warning(
        f"[models] Not in models/local/: {ids}. Hub load will be attempted if online."
    )
    return status
