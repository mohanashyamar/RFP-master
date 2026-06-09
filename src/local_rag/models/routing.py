"""Resolve model server URLs from catalog.json, servers.json, and environment."""

from __future__ import annotations

import json
import os
from functools import lru_cache

from local_rag.models.product_data import catalog_json_path
from local_rag.models.servers import load_servers

_CATALOG = catalog_json_path()


@lru_cache(maxsize=1)
def _catalog_models() -> dict[str, dict]:
    if not _CATALOG.is_file():
        return {}
    data = json.loads(_CATALOG.read_text(encoding="utf-8"))
    rows = data.get("models") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return {}
    return {str(row.get("id", "")): dict(row) for row in rows if row.get("id")}


def clear_routing_cache() -> None:
    _catalog_models.cache_clear()


def catalog_server_for_model(model_id: str) -> str:
    row = _catalog_models().get(model_id, {})
    return str(row.get("server", "") or "").strip()


def resolve_server_url(server_id: str) -> str:
    """Resolve container base URL for a registry server id."""
    sid = (server_id or "").strip()
    if not sid:
        return ""
    reg = load_servers().get(sid, {})
    env_key = str(reg.get("url_env", "") or "").strip()
    default_url = str(reg.get("default_url", "") or "").strip()
    if env_key:
        return os.getenv(env_key, default_url).strip() or default_url
    return default_url


def _resolve_server_url_from_catalog_row(row: dict) -> str:
    server = str(row.get("server", "") or "").strip()
    if not server:
        return ""
    return resolve_server_url(server)


def resolve_embedding_server_url(model_id: str) -> str:
    direct = (
        os.getenv("EMBEDDING_SERVER_URL", "").strip()
        or os.getenv("MODEL_SERVER_EMBED_URL", "").strip()
    )
    if direct:
        return direct
    row = _catalog_models().get(model_id, {})
    return _resolve_server_url_from_catalog_row(row)


def resolve_reranker_server_url(model_id: str) -> str:
    direct = (
        os.getenv("RERANKER_SERVER_URL", "").strip()
        or os.getenv("MODEL_SERVER_RERANK_URL", "").strip()
    )
    if direct:
        return direct
    row = _catalog_models().get(model_id, {})
    return _resolve_server_url_from_catalog_row(row)


def resolve_model_endpoint(model_id: str, *, role: str, default: str) -> str:
    """Resolve HTTP path from catalog row (fallback to default)."""
    row = _catalog_models().get((model_id or "").strip(), {})
    endpoint = str(row.get("endpoint", "") or "").strip()
    if endpoint:
        return endpoint if endpoint.startswith("/") else f"/{endpoint}"
    if role == "embedding":
        env_val = os.getenv("EMBEDDING_SERVER_ENDPOINT", "").strip()
    else:
        env_val = os.getenv("RERANKER_SERVER_ENDPOINT", "").strip()
    return env_val or default


def validate_embedding_route_for_ingest(model_id: str) -> str | None:
    """Return an error message when the manifest embedding model cannot reach a server."""
    mid = (model_id or "").strip()
    if not mid:
        return "Embedding model is not configured."
    if resolve_embedding_server_url(mid):
        return None
    server = catalog_server_for_model(mid)
    return (
        f"No model-server URL for embedding model '{mid}' "
        f"(catalog server={server!r} — check models/servers.json and env)."
    )
