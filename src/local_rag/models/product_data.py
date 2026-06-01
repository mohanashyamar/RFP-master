"""Canonical repo-root paths for models/*.json (not .env templates)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]


def repo_root() -> Path:
    return _REPO_ROOT


def models_dir() -> Path:
    return _REPO_ROOT / "models"


def catalog_json_path() -> Path:
    return models_dir() / "catalog.json"


def servers_json_path() -> Path:
    return models_dir() / "servers.json"


def search_stacks_json_path() -> Path:
    return models_dir() / "search_stacks.json"


@lru_cache(maxsize=1)
def load_search_stacks_document() -> dict[str, Any]:
    path = search_stacks_json_path()
    if not path.is_file():
        return {"stacks": [], "default_stack_id": ""}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {"stacks": [], "default_stack_id": ""}


def default_stack_id() -> str:
    return str(load_search_stacks_document().get("default_stack_id", "") or "").strip()


@lru_cache(maxsize=1)
def search_stacks_by_id() -> dict[str, dict[str, Any]]:
    doc = load_search_stacks_document()
    rows = doc.get("stacks") or []
    if not isinstance(rows, list):
        return {}
    return {str(row.get("id", "")): dict(row) for row in rows if row.get("id")}


def default_stack_row() -> dict[str, Any] | None:
    sid = default_stack_id()
    if not sid:
        return None
    return search_stacks_by_id().get(sid)


@lru_cache(maxsize=1)
def catalog_models_by_id() -> dict[str, dict[str, Any]]:
    path = catalog_json_path()
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("models") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("id"):
            out[str(row["id"])] = dict(row)
    return out


def clear_product_data_cache() -> None:
    load_search_stacks_document.cache_clear()
    search_stacks_by_id.cache_clear()
    catalog_models_by_id.cache_clear()
