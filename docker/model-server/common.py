"""Shared helpers for embed and rerank model-server containers."""

from __future__ import annotations

import gc
import hmac
import logging
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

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
    if "__" in dir_name:
        org, rest = dir_name.split("__", 1)
        if org and rest:
            return f"{org}/{rest}"
    idx = dir_name.find("-")
    if idx <= 0:
        return dir_name
    return f"{dir_name[:idx]}/{dir_name[idx + 1:]}"


def _is_filesystem_model_ref(model_id: str) -> bool:
    return model_id.startswith("/") or (len(model_id) > 1 and model_id[1] == ":")


def _hub_id_for_lookup(model_id: str) -> str:
    if _is_filesystem_model_ref(model_id):
        return hub_id_from_local_dir(Path(model_id).name)
    return model_id


def _existing_dir(path: Path) -> str | None:
    if path.is_dir():
        return str(path)
    return None


def resolve_local_model_ref(model_id: str) -> str:
    mid = (model_id or "").strip()
    if _is_filesystem_model_ref(mid):
        found = _existing_dir(Path(mid))
        if found:
            return found
    hub_id = _hub_id_for_lookup(mid)
    catalog_name = hub_id.replace("/", "__")
    hyphen_name = local_dir_name(hub_id)
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        for name in (catalog_name, hyphen_name, local_dir_name(mid)):
            found = _existing_dir(root / name)
            if found:
                return found
    models_root = Path(os.getenv("MODELS_ROOT", "/models"))
    for sub in ("embedding", "reranking", "llm"):
        for name in (catalog_name, local_dir_name(catalog_name), hyphen_name):
            found = _existing_dir(models_root / sub / name)
            if found:
                return found
    return hub_id


def _hub_id_from_catalog_dir_name(name: str) -> str:
    if "__" in name:
        org, repo = name.split("__", 1)
        if org and repo:
            return f"{org}/{repo}"
    return hub_id_from_local_dir(name)


def scan_local_model_ids() -> list[str]:
    found: set[str] = set()
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        for p in root.iterdir():
            if p.is_dir():
                found.add(_hub_id_from_catalog_dir_name(p.name))
    models_root = Path(os.getenv("MODELS_ROOT", "/models"))
    for sub in ("embedding", "reranking", "llm"):
        sub_dir = models_root / sub
        if not sub_dir.is_dir():
            continue
        for p in sub_dir.iterdir():
            if p.is_dir() and any(p.iterdir()):
                found.add(_hub_id_from_catalog_dir_name(p.name))
    return sorted(found)


def trust_remote_code_enabled() -> bool:
    """Opt-in flag for HuggingFace trust_remote_code (defaults to False for multi-tenant safety)."""
    return os.getenv("MODEL_SERVER_TRUST_REMOTE_CODE", "false").strip().lower() in _TRUE_VALUES


def preload_enabled() -> bool:
    return os.getenv("MODEL_SERVER_PRELOAD", "false").strip().lower() in {"1", "true", "yes"}


_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})


def model_auto_download_allowed() -> bool:
    """Automatic Hugging Face downloads require explicit ALLOW_MODEL_AUTO_DOWNLOAD=true."""
    return os.getenv("ALLOW_MODEL_AUTO_DOWNLOAD", "false").strip().lower() in _TRUE_VALUES


def enforce_model_download_policy() -> bool:
    """Force HF/Transformers offline unless automatic downloads are explicitly allowed."""
    if model_auto_download_allowed():
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        return False
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[name] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    return True


def download_disabled_message(model_ref: str) -> str:
    return (
        f"Model weights for '{model_ref}' are not present locally and automatic model downloads are "
        "disabled (ALLOW_MODEL_AUTO_DOWNLOAD=false). Mount pre-downloaded weights, or set "
        "ALLOW_MODEL_AUTO_DOWNLOAD=true to opt in."
    )


def download_on_start_enabled() -> bool:
    if not model_auto_download_allowed():
        return False
    return os.getenv("MODEL_SERVER_DOWNLOAD_ON_START", "true").strip().lower() in {"1", "true", "yes"}


def startup_embedding_models() -> list[str]:
    models = ["BAAI/bge-small-en-v1.5", default_embed_id()]
    extra = os.getenv("MODEL_SERVER_STARTUP_MODELS", "")
    models.extend(item.strip() for item in extra.split(",") if item.strip())
    unique: list[str] = []
    for model_id in models:
        if model_id not in unique:
            unique.append(model_id)
    return unique


def listen_port(default: str = "8002") -> int:
    return int(os.getenv("MODEL_SERVER_PORT", default))


def listen_host(*, default: str = "127.0.0.1") -> str:
    """Bind address for uvicorn. Container runtimes set MODEL_SERVER_BIND_HOST=0.0.0.0."""
    return os.getenv("MODEL_SERVER_BIND_HOST", default).strip() or default


def max_loaded_models() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_LOADED_MODELS") or "2").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


def max_concurrency() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_CONCURRENCY") or "4").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 4


class InferenceLimiter:
    """Process-local semaphore whose limit tracks MODEL_SERVER_MAX_CONCURRENCY."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._semaphore: threading.BoundedSemaphore | None = None
        self._limit = 0

    def get(self) -> threading.BoundedSemaphore:
        limit = max_concurrency()
        with self._lock:
            if self._semaphore is None or self._limit != limit:
                self._semaphore = threading.BoundedSemaphore(limit)
                self._limit = limit
            return self._semaphore


def require_internal_auth(
    authorization: str | None = Header(default=None),
) -> None:
    expected = (os.getenv("MODEL_SERVER_AUTH_TOKEN") or "").strip()
    if not expected:
        return
    raw = (authorization or "").strip()
    if not raw.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Model server authentication required.")
    provided = raw[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid model server authentication token.")


def local_files_only() -> bool:
    return not model_auto_download_allowed()


def require_local_weights(resolved: str, model_id: str) -> None:
    """Fail fast instead of letting the loader reach out to the Hugging Face Hub."""
    if model_auto_download_allowed():
        return
    path = Path(resolved)
    if path.is_dir() and any(path.iterdir()):
        return
    raise RuntimeError(download_disabled_message(model_id))


def evict_ordered_cache(cache: OrderedDict[str, Any], limit: int) -> None:
    evicted = False
    while len(cache) > limit:
        cache.popitem(last=False)
        evicted = True
    if evicted:
        gc.collect()


def effective_rerank_query(query: str, instruction: str | None) -> str:
    if (instruction or "").strip():
        return f"{instruction.strip()}\n{query}"
    return query


def rank_rerank_scores(documents: list[str], raw_scores: Any, top_n: int) -> list[dict[str, float | int]]:
    scores = [raw_scores] if isinstance(raw_scores, (int, float)) else list(raw_scores)
    ranked = sorted(
        [{"index": idx, "score": float(scores[idx])} for idx in range(len(documents))],
        key=lambda row: row["score"],
        reverse=True,
    )
    return ranked[: max(1, top_n)]


def role_lifespan(role: str, preload: Any):
    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        enforce_model_download_policy()
        log_model_load_context(role)
        if preload_enabled():
            preload()
        yield

    return _lifespan


def health_payload(
    *,
    loaded_embedding: list[str],
    loaded_reranker: list[str],
    role: str | None = None,
) -> dict[str, str | bool | list[str]]:
    payload: dict[str, str | bool | list[str]] = {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "loaded_embedding_models": loaded_embedding,
        "loaded_reranker_models": loaded_reranker,
    }
    if role:
        payload["role"] = role
    return payload


def capabilities_payload(
    *,
    loaded_embedding: list[str],
    loaded_reranker: list[str],
    default_embedding: str,
    default_rerank: str,
    role: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "server_id": server_id(),
        "policy": "lazy_hf",
        "offline": not model_auto_download_allowed(),
        "max_loaded_models": max_loaded_models(),
        "max_concurrency": max_concurrency(),
        "defaults": {"embedding": default_embedding, "rerank": default_rerank},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": loaded_embedding, "rerank": loaded_reranker},
    }
    if role:
        payload["role"] = role
    return payload


def run_embed(get_embedder: Any, limiter: InferenceLimiter, inputs: list[str], model: str | None) -> dict:
    if not inputs:
        return {"embeddings": []}
    model_id = (model or default_embed_id()).strip()
    with limiter.get():
        encoder = get_embedder(model_id)
        vectors = encoder.encode(inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


def run_rerank(
    get_reranker: Any,
    limiter: InferenceLimiter,
    *,
    query: str,
    documents: list[str],
    model: str | None,
    top_n: int,
    instruction: str | None,
) -> dict:
    if not documents:
        return {"results": []}
    model_id = (model or default_rerank_id()).strip()
    effective_query = effective_rerank_query(query, instruction)
    with limiter.get():
        cross = get_reranker(model_id)
        pairs = [[effective_query, doc] for doc in documents]
        raw_scores = cross.predict(pairs).tolist()
    return {"results": rank_rerank_scores(documents, raw_scores, top_n)}

