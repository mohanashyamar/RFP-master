"""Chroma client factory — PersistentClient (local) or HttpClient (RaaS)."""

from __future__ import annotations

import os
from typing import Any

import chromadb


def chroma_http_enabled() -> bool:
    return bool(os.getenv("CHROMA_HOST", "").strip())


def create_chroma_client(*, path: str | None = None) -> Any:
    """
    Return a Chroma client for the active deployment mode.

    When CHROMA_HOST is set, uses HttpClient (shared server).
    Otherwise uses PersistentClient at ``path`` (local dev).
    """
    host = os.getenv("CHROMA_HOST", "").strip()
    if host:
        port_raw = os.getenv("CHROMA_PORT", "8000").strip()
        try:
            port = int(port_raw)
        except ValueError:
            port = 8000
        ssl = os.getenv("CHROMA_SSL", "").strip().lower() in {"1", "true", "yes"}
        return chromadb.HttpClient(host=host, port=port, ssl=ssl)
    if not path:
        from local_rag import config

        path = str(config.active_vector_db_path())
    return chromadb.PersistentClient(path=path)
