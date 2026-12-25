"""HTTP client — delegate catalog downloads to the BGE model-server container."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx

from local_rag.models.routing import model_server_auth_headers

_DEFAULT_TIMEOUT = 30.0
_POLL_TIMEOUT = 10.0


@dataclass(frozen=True)
class RemoteDownloadProgress:
    model_id: str
    status: str
    download_pct: int
    error_message: str | None


def resolve_model_server_download_url() -> str:
    explicit = (os.getenv("MODEL_SERVER_DOWNLOAD_URL") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    embed = (os.getenv("MODEL_SERVER_EMBED_URL") or "").strip()
    if embed:
        return embed.rstrip("/")
    raise RuntimeError(
        "MODEL_SERVER_EMBED_URL or MODEL_SERVER_DOWNLOAD_URL is required for catalog downloads."
    )


def start_remote_download(*, model_id: str, repo_id: str, local_dir: str) -> bool:
    base = resolve_model_server_download_url()
    payload = {"model_id": model_id, "repo_id": repo_id, "local_dir": local_dir}
    headers = model_server_auth_headers()
    with httpx.Client(timeout=_DEFAULT_TIMEOUT) as client:
        response = client.post(f"{base}/catalog/download", json=payload, headers=headers) if headers else client.post(f"{base}/catalog/download", json=payload)
        response.raise_for_status()
        data = response.json()
    if isinstance(data, dict):
        return bool(data.get("started", True))
    return True


def fetch_remote_download_progress(model_id: str) -> RemoteDownloadProgress:
    base = resolve_model_server_download_url()
    headers = model_server_auth_headers()
    with httpx.Client(timeout=_POLL_TIMEOUT) as client:
        response = client.get(f"{base}/catalog/download/{model_id}", headers=headers) if headers else client.get(f"{base}/catalog/download/{model_id}")
        response.raise_for_status()
        data: dict[str, Any] = response.json()
    return RemoteDownloadProgress(
        model_id=str(data.get("model_id") or model_id),
        status=str(data.get("status") or "unknown"),
        download_pct=int(data.get("download_pct") or 0),
        error_message=(str(data["error_message"]) if data.get("error_message") else None),
    )


def remote_download_running(model_id: str) -> bool:
    try:
        progress = fetch_remote_download_progress(model_id)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return False
        raise
    return progress.status in {"pending", "running"}


def delete_remote_model_files(*, model_id: str, model_class: str, repo_id: str | None = None) -> None:
    base = resolve_model_server_download_url()
    payload: dict[str, str] = {"model_id": model_id, "model_class": model_class}
    if repo_id:
        payload["repo_id"] = repo_id
    headers = model_server_auth_headers()
    with httpx.Client(timeout=_DEFAULT_TIMEOUT) as client:
        kwargs: dict[str, Any] = {"json": payload}
        if headers:
            kwargs["headers"] = headers
        response = client.request("DELETE", f"{base}/catalog/files", **kwargs)
        response.raise_for_status()
