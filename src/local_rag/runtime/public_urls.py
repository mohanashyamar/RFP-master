"""Dev stack public, internal, and backend URL registry (single source of truth)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from local_rag.runtime.service_urls import compose_service_url

HEALTH_PATH = "/health"

DEFAULT_HOST_PORTS: dict[str, int] = {
    "ui": 8080,
    "api": 8000,
    "mcp": 8081,
    "chroma": 8100,
}

HOST_PORT_ENV_KEYS: dict[str, str] = {
    "ui": "SMARTD_HTTP_PORT",
    "api": "SMARTD_API_PORT",
    "mcp": "MCP_HOST_PORT",
    "chroma": "CHROMA_HOST_PORT",
}

INTERNAL_DEFAULTS: dict[str, str] = {
    "api": compose_service_url("api", 8000, internal=True),
    "chroma": compose_service_url("chroma", 8000, internal=True),
    "redis": "redis://redis:6379/0",
    "ingest_worker_health": compose_service_url("ingest-worker", 8001, HEALTH_PATH, internal=True),
    "smartd_api_target": compose_service_url("api", 8000, internal=True),
    "smartd_mcp_target": compose_service_url("mcp-gateway", 8081, internal=True),
}


def _model_server_backend_env_keys() -> tuple[str, ...]:
    from local_rag.models.servers import load_servers

    keys: list[str] = []
    for row in load_servers().values():
        env_key = str(row.get("url_env", "") or "").strip()
        if env_key:
            keys.append(env_key)
    return tuple(keys)


def backend_env_keys() -> tuple[str, ...]:
    return (
        "CHROMA_HOST",
        "CHROMA_PORT",
        "CHROMA_SSL",
        "REDIS_URL",
        "DATABASE_URL",
        "PGVECTOR_DSN",
        *_model_server_backend_env_keys(),
        "EMBEDDING_SERVER_URL",
        "RERANKER_SERVER_URL",
    )


BACKEND_ENV_KEYS = backend_env_keys()


def model_server_urls() -> dict[str, str]:
    """Registry server id → resolved base URL."""
    from local_rag.models.routing import resolve_server_url
    from local_rag.models.servers import load_servers

    out: dict[str, str] = {}
    for server_id in load_servers():
        url = resolve_server_url(server_id)
        if url:
            out[server_id] = url
    return out


def _model_server_env_lines_for_local() -> dict[str, str]:
    from local_rag.models.routing import resolve_server_url
    from local_rag.models.servers import load_servers

    lines: dict[str, str] = {}
    for server_id, row in load_servers().items():
        env_key = str(row.get("url_env", "") or "").strip()
        if not env_key:
            continue
        url = resolve_server_url(server_id)
        if url:
            lines[env_key] = url
    return lines


def _inference_models_env_lines() -> dict[str, str]:
    """Default embed/rerank from models/search_stacks.json (not .env templates)."""
    from local_rag.models.product_data import default_stack_row

    row = default_stack_row()
    if not row:
        return {}
    embed = str(row.get("embedding_model", "") or "").strip()
    rerank = str(row.get("reranker_model", "") or "").strip()
    if not embed or not rerank:
        return {}
    return {
        "EMBEDDING_MODEL": embed,
        "RERANKER_MODEL": rerank,
        "RETRIEVAL_PRESET": "recommended",
    }


def deploy_profile() -> str:
    return (os.getenv("SMARTD_DEPLOY_PROFILE") or "dev-docker").strip() or "dev-docker"


def public_host() -> str:
    return (os.getenv("SMARTD_PUBLIC_HOST") or "localhost").strip() or "localhost"


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def host_ports_from_env() -> dict[str, int]:
    return {
        "ui": _env_int("SMARTD_HTTP_PORT", DEFAULT_HOST_PORTS["ui"]),
        "api": _env_int("SMARTD_API_PORT", DEFAULT_HOST_PORTS["api"]),
        "mcp": _env_int("MCP_HOST_PORT", DEFAULT_HOST_PORTS["mcp"]),
        "chroma": _env_int("CHROMA_HOST_PORT", DEFAULT_HOST_PORTS["chroma"]),
    }


def derive_public_url(host: str, port: int, path: str = "") -> str:
    return compose_service_url(host, port, path, internal=False)


def apply_ports_to_env_dict(
    ports: dict[str, int],
    *,
    public_host_name: str | None = None,
    allocations: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Build full .env.local lines from resolved host ports (Tier 1 + internal anchors)."""
    host = (public_host_name or public_host()).strip() or "localhost"
    ui = ports["ui"]
    api = ports["api"]
    mcp = ports["mcp"]
    chroma = ports["chroma"]
    if api == chroma:
        raise ValueError("API and Chroma host ports must differ")
    out: dict[str, str] = {
        "SMARTD_HTTP_PORT": str(ui),
        "SMARTD_API_PORT": str(api),
        "MCP_HOST_PORT": str(mcp),
        "CHROMA_HOST_PORT": str(chroma),
        "SMARTD_PUBLIC_HOST": host,
        "SMARTD_PUBLIC_UI_URL": derive_public_url(host, ui),
        "SMARTD_PUBLIC_API_URL": derive_public_url(host, api),
        "SMARTD_PUBLIC_MCP_URL": derive_public_url(host, mcp, "/mcp"),
        "SMARTD_PUBLIC_CHROMA_URL": derive_public_url(host, chroma),
        "CORS_ALLOWED_ORIGINS": derive_public_url(host, ui),
        "CHROMA_HOST": os.getenv("CHROMA_HOST", "chroma").strip() or "chroma",
        "CHROMA_PORT": os.getenv("CHROMA_PORT", "8000").strip() or "8000",
        **_model_server_env_lines_for_local(),
        **_inference_models_env_lines(),
        "SMARTD_API_TARGET": os.getenv("SMARTD_API_TARGET", INTERNAL_DEFAULTS["smartd_api_target"]).strip()
        or INTERNAL_DEFAULTS["smartd_api_target"],
        "SMARTD_MCP_TARGET": os.getenv("SMARTD_MCP_TARGET", INTERNAL_DEFAULTS["smartd_mcp_target"]).strip()
        or INTERNAL_DEFAULTS["smartd_mcp_target"],
    }
    worker_health_port = os.getenv("INGEST_WORKER_HEALTH_HOST_PORT", "").strip()
    if worker_health_port:
        try:
            whp = int(worker_health_port)
            out["INGEST_WORKER_HEALTH_HOST_PORT"] = str(whp)
            out["SMARTD_PUBLIC_WORKER_HEALTH_URL"] = derive_public_url(host, whp, HEALTH_PATH)
        except ValueError:
            pass
    for key in ("SMARTD_PUBLIC_UI_URL", "SMARTD_PUBLIC_API_URL", "SMARTD_PUBLIC_MCP_URL"):
        override = os.getenv(key, "").strip()
        if override:
            out[key] = override
    if allocations:
        import json

        out["SMARTD_PORT_ALLOCATIONS_JSON"] = json.dumps(allocations)
    return out


def public_stack_urls() -> dict[str, str]:
    """Tier 1 — browser-facing URLs from env or derived defaults."""
    host = public_host()
    ports = host_ports_from_env()
    explicit_ui = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip()
    explicit_api = os.getenv("SMARTD_PUBLIC_API_URL", "").strip()
    explicit_mcp = os.getenv("SMARTD_PUBLIC_MCP_URL", "").strip()
    explicit_chroma = os.getenv("SMARTD_PUBLIC_CHROMA_URL", "").strip()
    return {
        "ui": explicit_ui or derive_public_url(host, ports["ui"]),
        "api": explicit_api or derive_public_url(host, ports["api"]),
        "mcp": explicit_mcp or derive_public_url(host, ports["mcp"], "/mcp"),
        "chroma": explicit_chroma or derive_public_url(host, ports["chroma"]),
    }


def internal_stack_urls() -> dict[str, str]:
    """Tier 2 — Docker network service URLs."""
    urls: dict[str, str] = {
        "api": os.getenv("SMARTD_API_TARGET", INTERNAL_DEFAULTS["api"]).strip() or INTERNAL_DEFAULTS["api"],
        "chroma": compose_service_url(
            os.getenv("CHROMA_HOST", "chroma").strip() or "chroma",
            os.getenv("CHROMA_PORT", "8000").strip() or "8000",
            internal=True,
        ),
        "redis": os.getenv("REDIS_URL", INTERNAL_DEFAULTS["redis"]).strip() or INTERNAL_DEFAULTS["redis"],
        "ingest_worker_health": INTERNAL_DEFAULTS["ingest_worker_health"],
    }
    urls.update(model_server_urls())
    return urls


def backend_service_urls() -> dict[str, str]:
    """Tier 3 — reachability targets for API / ingest-worker."""
    chroma_host = os.getenv("CHROMA_HOST", "").strip()
    chroma_port = os.getenv("CHROMA_PORT", "8000").strip() or "8000"
    chroma_ssl = os.getenv("CHROMA_SSL", "").strip().lower() in {"1", "true", "yes"}
    scheme = "https" if chroma_ssl else "http"
    chroma_url = ""
    if chroma_host:
        chroma_url = f"{scheme}://{chroma_host}:{chroma_port}"
    worker_health = ""
    whp = os.getenv("INGEST_WORKER_HEALTH_HOST_PORT", "").strip()
    if whp:
        try:
            worker_health = derive_public_url(public_host(), int(whp), HEALTH_PATH)
        except ValueError:
            pass
    if not worker_health:
        worker_health = os.getenv("INGEST_WORKER_HEALTH_URL", INTERNAL_DEFAULTS["ingest_worker_health"]).strip()
    servers = model_server_urls()
    payload: dict[str, str] = {
        "chroma_host": chroma_host,
        "chroma_port": chroma_port,
        "chroma_ssl": "true" if chroma_ssl else "false",
        "chroma_url": chroma_url,
        "redis_url": os.getenv("REDIS_URL", INTERNAL_DEFAULTS["redis"]).strip() or INTERNAL_DEFAULTS["redis"],
        "database_url": os.getenv("DATABASE_URL", "").strip(),
        "embedding_server_url": os.getenv("EMBEDDING_SERVER_URL", "").strip(),
        "reranker_server_url": os.getenv("RERANKER_SERVER_URL", "").strip(),
        "ingest_worker_health_url": worker_health,
    }
    for server_id, url in servers.items():
        payload[f"model_server__{server_id}"] = url
    return payload


def model_servers_from_backend(backend: dict[str, str]) -> dict[str, str]:
    """Extract registry server id → URL from a backend_service_urls() dict."""
    return {
        key.removeprefix("model_server__"): value
        for key, value in backend.items()
        if key.startswith("model_server__") and value
    }


def stack_paths() -> dict[str, str]:
    urls = public_stack_urls()
    api_base = urls["api"].rstrip("/")
    return {
        "openapi": f"{api_base}/api/docs",
        "health": f"{api_base}/api/health",
        "mcp_health": public_mcp_health_url(),
        "chroma_heartbeat": f"{urls['chroma'].rstrip('/')}/api/v2/heartbeat",
    }


def public_mcp_health_url() -> str:
    urls = public_stack_urls()
    base = urls["mcp"].rstrip("/")
    if base.endswith("/mcp"):
        return f"{base[:-4]}/health"
    return derive_public_url(public_host(), host_ports_from_env()["mcp"], HEALTH_PATH)


def parse_port_allocations() -> list[dict[str, Any]]:
    raw = os.getenv("SMARTD_PORT_ALLOCATIONS_JSON", "").strip()
    if not raw:
        return []
    import json

    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _probe_http_health(base_url: str, *, timeout_s: float = 3.0) -> bool:
    import httpx

    try:
        with httpx.Client(timeout=timeout_s) as client:
            response = client.get(f"{base_url.rstrip('/')}{HEALTH_PATH}")
            return response.status_code < 500
    except Exception:
        return False


def probe_reachability() -> dict[str, Any]:
    """Best-effort probes from this process (dev diagnostics)."""
    result: dict[str, Any] = {"chroma": None, "redis": None, "embedding_server": None}
    backend = backend_service_urls()
    if backend["chroma_url"]:
        result["chroma"] = _probe_http_health(backend["chroma_url"])
    model_servers: dict[str, bool | None] = {}
    for server_id, url in model_servers_from_backend(backend).items():
        model_servers[server_id] = _probe_http_health(url)
    if model_servers:
        result["model_servers"] = model_servers
        result["embedding_server"] = all(v is True for v in model_servers.values())
    explicit = backend.get("embedding_server_url", "").strip()
    if explicit:
        explicit_ok = _probe_http_health(explicit)
        if result["embedding_server"] is None:
            result["embedding_server"] = explicit_ok
        else:
            result["embedding_server"] = bool(result["embedding_server"]) and explicit_ok
    redis_url = backend["redis_url"]
    if redis_url.startswith("redis://"):
        try:
            parsed = urlparse(redis_url)
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 6379
            import socket

            with socket.create_connection((host, port), timeout=2.0):
                result["redis"] = True
        except Exception:
            result["redis"] = False
    return result


def build_dev_stack_payload() -> dict[str, Any]:
    ports = host_ports_from_env()
    urls = public_stack_urls()
    worker = backend_service_urls()
    profile = deploy_profile()
    note = (
        "Colocated worker uses internal_urls; remote worker must override with split-remote profile."
        if profile != "split-remote"
        else "split-remote: set CHROMA_HOST, REDIS_URL, and model URLs reachable from the worker host."
    )
    return {
        "profile": profile,
        "ports": ports,
        "public_urls": urls,
        "urls": urls,
        "internal_urls": internal_stack_urls(),
        "worker_backend": {
            "chroma_host": worker["chroma_host"],
            "chroma_port": int(worker["chroma_port"]) if worker["chroma_port"].isdigit() else worker["chroma_port"],
            "redis_url": worker["redis_url"],
            "model_servers": model_servers_from_backend(worker),
            "note": note,
        },
        "paths": stack_paths(),
        "allocations": parse_port_allocations(),
        "reachability": probe_reachability(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def resolve_mcp_public_url() -> str:
    explicit = os.getenv("SMARTD_PUBLIC_MCP_URL", "").strip()
    if explicit:
        return explicit
    return public_stack_urls()["mcp"]


def resolve_api_public_url() -> str:
    explicit = os.getenv("SMARTD_PUBLIC_API_URL", "").strip()
    if explicit:
        return explicit
    return public_stack_urls()["api"]


def format_stack_summary_lines() -> list[str]:
    payload = build_dev_stack_payload()
    ports = payload["ports"]
    urls = payload["public_urls"]
    paths = payload["paths"]
    lines = [
        "SmartD dev stack URLs",
        f"  RAG Studio:   {urls['ui']}",
        f"  API:          {urls['api']}",
        f"  API docs:     {paths['openapi']}",
        f"  API health:   {paths['health']}",
        f"  MCP:          {urls['mcp']}",
        f"  MCP health:   {paths['mcp_health']}",
        f"  Chroma:       {paths['chroma_heartbeat']}",
        f"  (ports ui={ports['ui']} api={ports['api']} mcp={ports['mcp']} chroma={ports['chroma']})",
    ]
    for alloc in payload.get("allocations") or []:
        if alloc.get("requested") != alloc.get("actual"):
            lines.append(
                f"  ! {alloc.get('service')}: port {alloc.get('requested')} -> {alloc.get('actual')} ({alloc.get('reason', '')})"
            )
    return lines
