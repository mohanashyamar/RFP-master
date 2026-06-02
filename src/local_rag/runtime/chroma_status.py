"""Chroma HTTP deployment metadata for API / UI (no secrets)."""

from __future__ import annotations

import os

from local_rag.health import chroma_reachable


def chroma_deployment_info() -> dict[str, object]:
    """Summarize how this deployment connects to Chroma (HTTP server only)."""
    host = os.getenv("CHROMA_HOST", "").strip()
    port_raw = os.getenv("CHROMA_PORT", "8000").strip() or "8000"
    ssl = os.getenv("CHROMA_SSL", "").strip().lower() in {"1", "true", "yes"}
    configured = bool(host)
    scheme = "https" if ssl else "http"
    endpoint = f"{scheme}://{host}:{port_raw}" if configured else ""
    reachable = chroma_reachable() if configured else False
    return {
        "mode": "http_server",
        "configured": configured,
        "host": host,
        "port": port_raw,
        "ssl": ssl,
        "endpoint": endpoint,
        "reachable": reachable,
    }
