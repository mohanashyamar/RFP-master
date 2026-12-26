"""Embedding-only model-server container."""

from __future__ import annotations

import gc
import hmac
import os
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from common import (
    default_embed_id,
    download_disabled_message,
    enforce_model_download_policy,
    listen_host,
    listen_port,
    log_model_load_context,
    model_auto_download_allowed,
    preload_enabled,
    resolve_local_model_ref,
    scan_local_model_ids,
    server_id,
    trust_remote_code_enabled,
)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    enforce_model_download_policy()
    log_model_load_context("embed")
    if preload_enabled():
        _get_embedder(default_embed_id())
    yield


app = FastAPI(title="Nexus RAG Platform Embed Server", lifespan=_lifespan)
_embedders: OrderedDict[str, Any] = OrderedDict()
_lock = threading.RLock()
_semaphore_lock = threading.Lock()
_inference_semaphore: threading.BoundedSemaphore | None = None
_inference_semaphore_limit: int = 0


def _max_loaded_models() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_LOADED_MODELS") or "2").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


def _max_concurrency() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_CONCURRENCY") or "4").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 4


def _get_inference_semaphore() -> threading.BoundedSemaphore:
    global _inference_semaphore, _inference_semaphore_limit
    limit = _max_concurrency()
    with _semaphore_lock:
        if _inference_semaphore is None or _inference_semaphore_limit != limit:
            _inference_semaphore = threading.BoundedSemaphore(limit)
            _inference_semaphore_limit = limit
        return _inference_semaphore


def _require_internal_auth(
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


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


def _local_files_only() -> bool:
    return not model_auto_download_allowed()


def _require_local(resolved: str, model_id: str) -> None:
    """Fail fast instead of letting the loader reach out to the Hugging Face Hub."""
    if model_auto_download_allowed():
        return
    path = Path(resolved)
    if path.is_dir() and any(path.iterdir()):
        return
    raise RuntimeError(download_disabled_message(model_id))


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _lock:
        if mid in _embedders:
            _embedders.move_to_end(mid)
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        resolved = resolve_local_model_ref(mid)
        _require_local(resolved, mid)
        encoder = SentenceTransformer(
            resolved,
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=_local_files_only(),
        )
        _embedders[mid] = encoder
        _embedders.move_to_end(mid)
        evicted = False
        while len(_embedders) > _max_loaded_models():
            _embedders.popitem(last=False)
            evicted = True
        if evicted:
            gc.collect()
        return encoder


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    with _lock:
        loaded = sorted(_embedders.keys())
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "embed",
        "loaded_embedding_models": loaded,
        "loaded_reranker_models": [],
    }


@app.get("/capabilities", dependencies=[Depends(_require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_embedders.keys())
    return {
        "server_id": server_id(),
        "role": "embed",
        "policy": "lazy_hf",
        "offline": not model_auto_download_allowed(),
        "max_loaded_models": _max_loaded_models(),
        "max_concurrency": _max_concurrency(),
        "defaults": {"embedding": default_embed_id(), "rerank": ""},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": loaded, "rerank": []},
    }


@app.post("/embed", dependencies=[Depends(_require_internal_auth)])
def embed(req: EmbedRequest) -> dict:
    if not req.inputs:
        return {"embeddings": []}
    model_id = (req.model or default_embed_id()).strip()
    with _get_inference_semaphore():
        encoder = _get_embedder(model_id)
        vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
