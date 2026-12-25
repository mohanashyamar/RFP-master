"""Embedding-only model-server container."""

from __future__ import annotations

import threading
from typing import Any

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

from common import (
    default_embed_id,
    listen_host,
    listen_port,
    log_model_load_context,
    preload_enabled,
    resolve_local_model_ref,
    scan_local_model_ids,
    server_id,
    trust_remote_code_enabled,
)

app = FastAPI(title="Nexus RAG Platform Embed Server")
_embedders: dict[str, Any] = {}
_lock = threading.Lock()


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _lock:
        if mid in _embedders:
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
        return encoder


@app.on_event("startup")
def _startup() -> None:
    from common import enforce_model_download_policy

    enforce_model_download_policy()
    log_model_load_context("embed")
    if preload_enabled():
        _get_embedder(default_embed_id())


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "embed",
        "loaded_embedding_models": sorted(_embedders.keys()),
        "loaded_reranker_models": [],
    }


@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "server_id": server_id(),
        "role": "embed",
        "policy": "lazy_hf",
        "defaults": {"embedding": default_embed_id(), "rerank": ""},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": sorted(_embedders.keys()), "rerank": []},
    }


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    model_id = (req.model or default_embed_id()).strip()
    encoder = _get_embedder(model_id)
    vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))


def _local_files_only() -> bool:
    from common import model_auto_download_allowed

    return not model_auto_download_allowed()


def _require_local(resolved: str, model_id: str) -> None:
    """Fail fast instead of letting the loader reach out to the Hugging Face Hub."""
    from pathlib import Path as _Path

    from common import download_disabled_message, model_auto_download_allowed

    if model_auto_download_allowed():
        return
    path = _Path(resolved)
    if path.is_dir() and any(path.iterdir()):
        return
    raise RuntimeError(download_disabled_message(model_id))
