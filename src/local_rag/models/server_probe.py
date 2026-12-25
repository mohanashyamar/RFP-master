"""Live model-server capabilities probe (short TTL cache per server)."""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from local_rag.models.routing import MODEL_SERVER_REGISTRY, model_server_auth_headers, resolve_server_url

_CACHE_TTL_S = 30.0
_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}


def clear_server_probe_cache() -> None:
    _cache.clear()


def _local_dir_key(model_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", (model_id or "").strip()).strip("-")


def _model_in_local_set(model_id: str, local_models: set[str]) -> bool:
    mid = (model_id or "").strip()
    if not mid:
        return False
    if mid in local_models:
        return True
    return _local_dir_key(mid) in local_models


def _capabilities_path(server_id: str) -> str:
    reg = MODEL_SERVER_REGISTRY.get(server_id, {})
    path = str(reg.get("capabilities_path", "/capabilities") or "/capabilities").strip()
    if not path.startswith("/"):
        path = f"/{path}"
    return path


def fetch_server_capabilities(
    server_id: str,
    *,
    timeout_s: float = 3.0,
    use_cache: bool = True,
) -> dict[str, Any] | None:
    """Return capabilities JSON or None if unreachable."""
    sid = (server_id or "").strip()
    if not sid:
        return None
    now = time.monotonic()
    if use_cache and sid in _cache:
        ts, payload = _cache[sid]
        if now - ts < _CACHE_TTL_S:
            return payload
    base = resolve_server_url(sid)
    if not base:
        _cache[sid] = (now, None)
        return None
    url = f"{base.rstrip('/')}{_capabilities_path(sid)}"
    payload: dict[str, Any] | None = None
    try:
        headers = model_server_auth_headers()
        with httpx.Client(timeout=timeout_s) as client:
            response = client.get(url, headers=headers) if headers else client.get(url)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, dict):
                    payload = data
    except Exception:
        payload = None
    _cache[sid] = (now, payload)
    return payload


def model_availability_on_server(
    server_id: str,
    model_id: str,
    *,
    role: str = "embedding",
) -> dict[str, Any]:
    """
    Whether a catalog model is available on its server.

    Returns installed, ready, status (local|loaded|lazy|unreachable).
    """
    sid = (server_id or "").strip()
    mid = (model_id or "").strip()
    base = resolve_server_url(sid)
    if not sid or not base:
        return {
            "installed": False,
            "ready": False,
            "status": "unreachable",
            "server_id": sid,
        }
    caps = fetch_server_capabilities(sid)
    if caps is None:
        return {
            "installed": False,
            "ready": False,
            "status": "unreachable",
            "server_id": sid,
        }
    policy = str(caps.get("policy", "") or "").strip().lower()
    local_models = {str(m) for m in (caps.get("local_models") or []) if m}
    loaded_block = caps.get("loaded") if isinstance(caps.get("loaded"), dict) else {}
    loaded_key = "embedding" if role == "embedding" else "rerank"
    loaded_set = {str(m) for m in (loaded_block.get(loaded_key) or []) if m}
    if _model_in_local_set(mid, local_models):
        return {"installed": True, "ready": True, "status": "local", "server_id": sid}
    if mid in loaded_set:
        return {"installed": True, "ready": True, "status": "loaded", "server_id": sid}
    if policy == "lazy_hf" and not caps.get("offline"):
        return {"installed": True, "ready": True, "status": "lazy", "server_id": sid}
    return {"installed": False, "ready": False, "status": "unavailable", "server_id": sid}
