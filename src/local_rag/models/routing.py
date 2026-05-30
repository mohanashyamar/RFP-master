"""Resolve model server URLs from catalog.json and environment."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_CATALOG = _ROOT / "models" / "catalog.json"

_SERVER_ENV = {
    "model-server-jina": "MODEL_SERVER_JINA_URL",
    "model-server-bge": "MODEL_SERVER_BGE_URL",
}


@lru_cache(maxsize=1)
def _catalog_models() -> dict[str, dict]:
    if not _CATALOG.is_file():
        return {}
    data = json.loads(_CATALOG.read_text(encoding="utf-8"))
    rows = data.get("models") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return {}
    return {str(row.get("id", "")): dict(row) for row in rows if row.get("id")}


def resolve_embedding_server_url(model_id: str) -> str:
    direct = os.getenv("EMBEDDING_SERVER_URL", "").strip()
    if direct:
        return direct
    row = _catalog_models().get(model_id, {})
    server = str(row.get("server", "") or "").strip()
    env_key = _SERVER_ENV.get(server, "")
    if env_key:
        return os.getenv(env_key, "").strip()
    return ""


def resolve_reranker_server_url(model_id: str) -> str:
    direct = os.getenv("RERANKER_SERVER_URL", "").strip()
    if direct:
        return direct
    row = _catalog_models().get(model_id, {})
    server = str(row.get("server", "") or "").strip()
    env_key = _SERVER_ENV.get(server, "")
    if env_key:
        return os.getenv(env_key, "").strip()
    return ""
