"""Resolve model server URLs from catalog metadata and environment."""

from __future__ import annotations

import os

from local_rag.compatibility.catalog import get_model_spec

# Docker-compose defaults when URL env vars are unset (not loaded from JSON).
_COMPOSE_DEFAULT_URLS: dict[str, str] = {
    "embed-server": "http://bge:8002",
    "rerank-server": "http://bge:8002",
    "bge": "http://bge:8002",
    "model-server-jina": "http://model-server-jina:8001",
}

MODEL_SERVER_REGISTRY: dict[str, dict[str, str]] = {
    "bge": {"url_env": "MODEL_SERVER_EMBED_URL", "capabilities_path": "/capabilities"},
    "embed-server": {"url_env": "MODEL_SERVER_EMBED_URL", "capabilities_path": "/capabilities"},
    "rerank-server": {"url_env": "MODEL_SERVER_RERANK_URL", "capabilities_path": "/capabilities"},
    "model-server-jina": {"url_env": "MODEL_SERVER_JINA_URL", "capabilities_path": "/capabilities"},
}

_SERVER_HOST_PORT: dict[str, tuple[str, str, str]] = {
    "embed-server": ("MODEL_SERVER_EMBED_HOST", "MODEL_SERVER_EMBED_PORT", "8002"),
    "rerank-server": ("MODEL_SERVER_RERANK_HOST", "MODEL_SERVER_RERANK_PORT", "8002"),
    "bge": ("MODEL_SERVER_EMBED_HOST", "MODEL_SERVER_EMBED_PORT", "8002"),
}


def _server_url_from_host_port(host_env: str, port_env: str, *, default_port: str) -> str:
    host = os.getenv(host_env, "").strip()
    if not host:
        return ""
    port = os.getenv(port_env, "").strip() or default_port
    scheme = os.getenv("MODEL_SERVER_SCHEME", "http").strip() or "http"
    return f"{scheme}://{host}:{port}"


def list_known_server_ids() -> list[str]:
    return sorted(MODEL_SERVER_REGISTRY.keys())


def clear_routing_cache() -> None:
    from local_rag.compatibility.catalog import clear_catalog_cache

    clear_catalog_cache()


def catalog_server_for_model(model_id: str) -> str:
    spec = get_model_spec(model_id)
    if spec is None:
        return ""
    if spec.cloud_inference_provider:
        return str(spec.cloud_inference_provider)
    if spec.role == "rerank":
        return "rerank-server"
    return "embed-server"


def resolve_server_url(server_id: str) -> str:
    """Resolve container base URL for legacy server ids via environment."""
    sid = (server_id or "").strip()
    sid_lower = sid.lower()
    env_map = {
        "embed-server": ("EMBEDDING_SERVER_URL", "MODEL_SERVER_EMBED_URL"),
        "rerank-server": ("RERANKER_SERVER_URL", "MODEL_SERVER_RERANK_URL"),
        "bge": ("EMBEDDING_SERVER_URL", "MODEL_SERVER_EMBED_URL"),
        "model-server-jina": ("MODEL_SERVER_JINA_URL",),
    }
    keys = env_map.get(sid_lower, ())
    for key in keys:
        value = os.getenv(key, "").strip()
        if value:
            return value
    host_port = _SERVER_HOST_PORT.get(sid_lower)
    if host_port is not None:
        built = _server_url_from_host_port(
            host_port[0],
            host_port[1],
            default_port=host_port[2],
        )
        if built:
            return built
    return _COMPOSE_DEFAULT_URLS.get(sid_lower, "")


def resolve_embedding_server_url(model_id: str) -> str:
    direct = (
        os.getenv("EMBEDDING_SERVER_URL", "").strip()
        or os.getenv("MODEL_SERVER_EMBED_URL", "").strip()
        or _server_url_from_host_port("MODEL_SERVER_EMBED_HOST", "MODEL_SERVER_EMBED_PORT", default_port="8002")
    )
    if direct:
        return direct
    return resolve_server_url(catalog_server_for_model(model_id))


def resolve_reranker_server_url(model_id: str) -> str:
    direct = (
        os.getenv("RERANKER_SERVER_URL", "").strip()
        or os.getenv("MODEL_SERVER_RERANK_URL", "").strip()
        or _server_url_from_host_port("MODEL_SERVER_RERANK_HOST", "MODEL_SERVER_RERANK_PORT", default_port="8002")
    )
    if direct:
        return direct
    return resolve_server_url(catalog_server_for_model(model_id))


def resolve_model_endpoint(model_id: str, *, role: str, default: str) -> str:
    spec = get_model_spec((model_id or "").strip())
    endpoint = str(spec.endpoint or "").strip() if spec is not None else ""
    if endpoint:
        return endpoint if endpoint.startswith("/") else f"/{endpoint}"
    if role == "embedding":
        env_val = os.getenv("EMBEDDING_SERVER_ENDPOINT", "").strip()
    else:
        env_val = os.getenv("RERANKER_SERVER_ENDPOINT", "").strip()
    return env_val or default


def embedding_inference_configured(model_id: str, manifest: dict | None = None) -> bool:
    from local_rag.db.model_catalog_resolve import catalog_row_for_repo
    from local_rag.providers.inference_backend import (
        cohere_cloud_configured,
        jina_cloud_configured,
        resolve_embedding_backend,
    )

    mid = (model_id or "").strip()
    if not mid:
        return False
    row = catalog_row_for_repo(mid)
    backend = resolve_embedding_backend(manifest, catalog_row=row)
    if backend == "jina_cloud":
        return jina_cloud_configured(catalog_model_id=mid)
    if backend == "cohere_cloud":
        return cohere_cloud_configured(catalog_model_id=mid)
    return bool(resolve_embedding_server_url(mid))


def reranker_inference_configured(model_id: str, manifest: dict | None = None) -> bool:
    from local_rag.db.model_catalog_resolve import catalog_row_for_repo
    from local_rag.providers.inference_backend import (
        cohere_cloud_configured,
        jina_cloud_configured,
        resolve_reranker_backend,
    )

    mid = (model_id or "").strip()
    if not mid:
        return False
    row = catalog_row_for_repo(mid)
    backend = resolve_reranker_backend(manifest, catalog_row=row)
    if backend == "jina_cloud":
        return jina_cloud_configured(catalog_model_id=mid)
    if backend == "cohere_cloud":
        return cohere_cloud_configured(catalog_model_id=mid)
    return bool(resolve_reranker_server_url(mid))


def validate_embedding_route_for_ingest(model_id: str) -> str | None:
    mid = (model_id or "").strip()
    if not mid:
        return "Embedding model is not configured."
    if embedding_inference_configured(mid):
        return None
    from local_rag.db.model_catalog_resolve import catalog_row_for_repo
    from local_rag.providers.inference_backend import resolve_embedding_backend

    row = catalog_row_for_repo(mid)
    backend = resolve_embedding_backend(catalog_row=row)
    if backend == "jina_cloud":
        return (
            f"Jina Cloud API key is not connected for embedding model '{mid}'. "
            "Connect the model under Platform → Organization defaults → Cloud inference models."
        )
    if backend == "cohere_cloud":
        return (
            f"Cohere Cloud API key is not connected for embedding model '{mid}'. "
            "Connect the model under Platform → Organization defaults → Cloud inference models."
        )
    return (
        f"No model-server URL for embedding model '{mid}'. "
        "Set EMBEDDING_SERVER_URL or provision an active catalog model."
    )

def model_server_auth_headers() -> dict[str, str]:
    """Return Bearer auth headers for internal model-server requests when configured."""
    token = (os.getenv("MODEL_SERVER_AUTH_TOKEN") or "").strip()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}
