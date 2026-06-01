"""Model-server container registry (models/servers.json)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[3]
_SERVERS_JSON = _ROOT / "models" / "servers.json"


@lru_cache(maxsize=1)
def load_servers() -> dict[str, dict[str, Any]]:
    if not _SERVERS_JSON.is_file():
        return {}
    data = json.loads(_SERVERS_JSON.read_text(encoding="utf-8"))
    rows = data.get("servers") if isinstance(data, dict) else []
    if not isinstance(rows, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        server_id = str(row.get("id", "") or "").strip()
        if server_id:
            out[server_id] = dict(row)
    return out


def clear_servers_cache() -> None:
    load_servers.cache_clear()


def list_server_ids() -> list[str]:
    return sorted(load_servers().keys())
