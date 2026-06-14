"""Chroma HTTP deployment metadata for API / UI (no secrets)."""

from __future__ import annotations

import os

from local_rag.health import chroma_reachable


def chroma_deployment_info() -> dict[str, object]:
    """Summarize how this deployment connects to Chroma (HTTP server only)."""
    from local_rag.db.vector_db_catalog_resolve import resolve_chroma_connection_from_catalog
    from local_rag.org.context import get_active_org_id

    catalog_conn = resolve_chroma_connection_from_catalog(get_active_org_id())
    if catalog_conn:
        host = catalog_conn["host"]
        port_raw = str(catalog_conn["port"])
        ssl = bool(catalog_conn["ssl"])
        source = "catalog"
    else:
        host = os.getenv("CHROMA_HOST", "").strip()
        port_raw = os.getenv("CHROMA_PORT", "8000").strip() or "8000"
        ssl = os.getenv("CHROMA_SSL", "").strip().lower() in {"1", "true", "yes"}
        source = "env"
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
        "source": source,
    }
