"""Shared helpers for embed and rerank model-server containers."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)


def server_id() -> str:
    return (os.getenv("SERVER_ID") or "model-server").strip()


def log_model_load_context(role: str) -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info(
        "model-server startup role=%s server_id=%s HF_HOME=%s HF_HUB_OFFLINE=%s",
        role,
        server_id(),
        os.getenv("HF_HOME", "/app/.cache/huggingface"),
        os.getenv("HF_HUB_OFFLINE", ""),
    )


def default_embed_id() -> str:
    resolved = os.getenv("EMBEDDING_MODEL", "").strip()
    if not resolved:
        raise RuntimeError("EMBEDDING_MODEL env is required for model-server startup")
    return resolved


def default_rerank_id() -> str:
    resolved = os.getenv("RERANKER_MODEL", "").strip()
    if not resolved:
        raise RuntimeError("RERANKER_MODEL env is required for model-server startup")
    return resolved


def local_dir_name(model_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", model_id.strip()).strip("-")


def hub_id_from_local_dir(dir_name: str) -> str:
    if "/" in dir_name:
        return dir_name
    idx = dir_name.find("-")
    if idx <= 0:
        return dir_name
    return f"{dir_name[:idx]}/{dir_name[idx + 1:]}"


def resolve_local_model_ref(model_id: str) -> str:
    mid = (model_id or "").strip()
    if mid.startswith("/") or (len(mid) > 1 and mid[1] == ":"):
        candidate = Path(mid)
        if candidate.is_dir():
            return str(candidate)
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        candidate = root / local_dir_name(mid)
        if candidate.is_dir():
            return str(candidate)
    models_root = Path(os.getenv("MODELS_ROOT", "/models"))
    for sub in ("embedding", "reranking", "llm"):
        candidate = models_root / sub / local_dir_name(mid.replace("/", "__"))
        if candidate.is_dir():
            return str(candidate)
    return mid


def scan_local_model_ids() -> list[str]:
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if not root.is_dir():
        return []
    return sorted(hub_id_from_local_dir(p.name) for p in root.iterdir() if p.is_dir())


def preload_enabled() -> bool:
    return os.getenv("MODEL_SERVER_PRELOAD", "false").strip().lower() in {"1", "true", "yes"}


def listen_port(default: str = "8002") -> int:
    return int(os.getenv("MODEL_SERVER_PORT", default))


def listen_host(*, default: str = "127.0.0.1") -> str:
    """Bind address for uvicorn. Container runtimes set MODEL_SERVER_BIND_HOST=0.0.0.0."""
    return os.getenv("MODEL_SERVER_BIND_HOST", default).strip() or default
